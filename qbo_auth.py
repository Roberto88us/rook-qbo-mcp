"""QBO OAuth2 flow and token management with encryption at rest."""
import os, json, time, base64, hashlib, secrets, webbrowser
from pathlib import Path
from urllib.parse import urlencode, parse_qs, urlparse
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
import httpx
from cryptography.fernet import Fernet
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent / ".env")

CLIENT_ID = os.getenv("QBO_CLIENT_ID")
CLIENT_SECRET = os.getenv("QBO_CLIENT_SECRET")
REDIRECT_URI = os.getenv("QBO_REDIRECT_URI", "http://localhost:8765/callback")
ENVIRONMENT = os.getenv("QBO_ENVIRONMENT", "sandbox")
REALM_ID = os.getenv("QBO_REALM_ID")

TOKENS_DIR = Path(__file__).parent / ".tokens"
TOKENS_DIR.mkdir(exist_ok=True)
TOKENS_FILE = TOKENS_DIR / "qbo.enc"
KEY_FILE = TOKENS_DIR / ".key"

AUTH_URL = "https://appcenter.intuit.com/connect/oauth2"
TOKEN_URL = "https://oauth.platform.intuit.com/oauth2/v1/tokens/bearer"
REVOKE_URL = "https://developer.api.intuit.com/v2/oauth2/tokens/revoke"

def _get_or_create_key() -> bytes:
    if KEY_FILE.exists():
        return KEY_FILE.read_bytes()
    # Derive key from hardware ID + salt so tokens are bound to this machine
    try:
        import subprocess
        hw = subprocess.check_output(
            ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
            stderr=subprocess.DEVNULL
        ).decode()
        hw_id = next((l.split('"')[-2] for l in hw.split("\n") if "IOPlatformUUID" in l), "fallback")
    except Exception:
        hw_id = "fallback"
    salt = secrets.token_bytes(16)
    material = hashlib.pbkdf2_hmac("sha256", hw_id.encode(), salt, 100_000, 32)
    key = base64.urlsafe_b64encode(material)
    KEY_FILE.write_bytes(key)
    os.chmod(KEY_FILE, 0o600)
    return key

def _save_tokens(tokens: dict):
    fernet = Fernet(_get_or_create_key())
    encrypted = fernet.encrypt(json.dumps(tokens).encode())
    TOKENS_FILE.write_bytes(encrypted)
    os.chmod(TOKENS_FILE, 0o600)

def _load_tokens() -> dict | None:
    if not TOKENS_FILE.exists():
        return None
    fernet = Fernet(_get_or_create_key())
    try:
        data = fernet.decrypt(TOKENS_FILE.read_bytes())
        return json.loads(data)
    except Exception:
        return None

def _exchange_code_for_tokens(code: str, realm_id: str) -> dict:
    auth_header = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
    r = httpx.post(
        TOKEN_URL,
        headers={
            "Authorization": f"Basic {auth_header}",
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        data={"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT_URI},
        timeout=30,
    )
    r.raise_for_status()
    tokens = r.json()
    tokens["realm_id"] = realm_id
    tokens["obtained_at"] = int(time.time())
    return tokens

def refresh_access_token() -> dict:
    tokens = _load_tokens()
    if not tokens:
        raise RuntimeError("No tokens on disk. Run: python qbo_auth.py")
    auth_header = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
    r = httpx.post(
        TOKEN_URL,
        headers={
            "Authorization": f"Basic {auth_header}",
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]},
        timeout=30,
    )
    r.raise_for_status()
    new_tokens = r.json()
    new_tokens["realm_id"] = tokens["realm_id"]
    new_tokens["obtained_at"] = int(time.time())
    _save_tokens(new_tokens)
    return new_tokens

def get_valid_access_token() -> tuple[str, str]:
    """Returns (access_token, realm_id). Auto-refreshes if near expiry."""
    tokens = _load_tokens()
    if not tokens:
        raise RuntimeError("No tokens. Run: python qbo_auth.py")
    age = int(time.time()) - tokens.get("obtained_at", 0)
    expires_in = tokens.get("expires_in", 3600)
    if age > (expires_in - 300):
        tokens = refresh_access_token()
    return tokens["access_token"], tokens["realm_id"]

# --- OAuth onboarding flow (run as script) ---

_callback_result = {}

class _CallbackHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path != "/callback":
            self.send_response(404); self.end_headers(); return
        params = parse_qs(parsed.query)
        _callback_result["code"] = params.get("code", [None])[0]
        _callback_result["realmId"] = params.get("realmId", [None])[0]
        _callback_result["state"] = params.get("state", [None])[0]
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(b"<h2>QBO authorization complete. You can close this tab.</h2>")
    def log_message(self, *a, **kw): pass

def onboard():
    if not CLIENT_ID or not CLIENT_SECRET:
        print("ERROR: Set QBO_CLIENT_ID and QBO_CLIENT_SECRET in .env")
        return
    state = secrets.token_urlsafe(16)
    params = {
        "client_id": CLIENT_ID,
        "scope": "com.intuit.quickbooks.accounting",
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "state": state,
    }
    auth_url = f"{AUTH_URL}?{urlencode(params)}"
    print(f"\n▶ Headless mode — no browser will open here.")
    print(f"   On your LAPTOP, open this URL in a browser:\n")
    print(f"   {auth_url}\n")
    print(f"   Waiting for callback on port 8765 (up to 5 minutes)...\n")

    server = HTTPServer(("localhost", 8765), _CallbackHandler)
    t = Thread(target=server.handle_request, daemon=True)
    t.start()
    # webbrowser.open(auth_url)  # disabled for headless
    t.join(timeout=300)
    server.server_close()

    if not _callback_result.get("code"):
        print("ERROR: No authorization code received. Timed out?")
        return
    if _callback_result.get("state") != state:
        print("ERROR: State mismatch. Possible CSRF.")
        return

    realm_id = _callback_result["realmId"]
    print(f"✓ Got authorization code. Realm: {realm_id}")
    tokens = _exchange_code_for_tokens(_callback_result["code"], realm_id)
    _save_tokens(tokens)
    print(f"✓ Tokens saved and encrypted at {TOKENS_FILE}")
    print(f"✓ Environment: {ENVIRONMENT}")
    print(f"✓ Realm ID in tokens: {realm_id}")
    if REALM_ID and realm_id != REALM_ID:
        print(f"⚠ Note: realm from OAuth ({realm_id}) differs from .env QBO_REALM_ID ({REALM_ID}). Using OAuth value.")

if __name__ == "__main__":
    onboard()
