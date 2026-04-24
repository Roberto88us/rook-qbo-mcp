"""Thin wrapper over QBO REST v3 API with automatic token refresh and error handling."""
import os
from typing import Any
import httpx
from dotenv import load_dotenv
from pathlib import Path
from qbo_auth import get_valid_access_token

load_dotenv(Path(__file__).parent / ".env")

ENVIRONMENT = os.getenv("QBO_ENVIRONMENT", "sandbox")
BASE_URL = (
    "https://sandbox-quickbooks.api.intuit.com"
    if ENVIRONMENT == "sandbox"
    else "https://quickbooks.api.intuit.com"
)

class QBOError(Exception):
    pass

def _headers(access_token: str) -> dict:
    return {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }

def query(q: str) -> dict:
    """Run a QBO SQL-like query via /query endpoint."""
    access_token, realm_id = get_valid_access_token()
    url = f"{BASE_URL}/v3/company/{realm_id}/query"
    r = httpx.get(url, headers=_headers(access_token), params={"query": q}, timeout=60)
    if r.status_code >= 400:
        raise QBOError(f"QBO {r.status_code}: {r.text}")
    return r.json().get("QueryResponse", {})

def get_entity(entity: str, entity_id: str) -> dict:
    access_token, realm_id = get_valid_access_token()
    url = f"{BASE_URL}/v3/company/{realm_id}/{entity.lower()}/{entity_id}"
    r = httpx.get(url, headers=_headers(access_token), timeout=60)
    if r.status_code >= 400:
        raise QBOError(f"QBO {r.status_code}: {r.text}")
    return r.json().get(entity, {})

def create_entity(entity: str, payload: dict) -> dict:
    access_token, realm_id = get_valid_access_token()
    url = f"{BASE_URL}/v3/company/{realm_id}/{entity.lower()}"
    r = httpx.post(url, headers=_headers(access_token), json=payload, timeout=60)
    if r.status_code >= 400:
        raise QBOError(f"QBO {r.status_code}: {r.text}")
    return r.json().get(entity, {})

def update_entity(entity: str, payload: dict) -> dict:
    """QBO uses sparse update: include Id, SyncToken, and fields to change."""
    access_token, realm_id = get_valid_access_token()
    url = f"{BASE_URL}/v3/company/{realm_id}/{entity.lower()}"
    payload["sparse"] = True
    r = httpx.post(url, headers=_headers(access_token), json=payload, timeout=60)
    if r.status_code >= 400:
        raise QBOError(f"QBO {r.status_code}: {r.text}")
    return r.json().get(entity, {})

def get_report(report: str, params: dict | None = None) -> dict:
    access_token, realm_id = get_valid_access_token()
    url = f"{BASE_URL}/v3/company/{realm_id}/reports/{report}"
    r = httpx.get(url, headers=_headers(access_token), params=params or {}, timeout=60)
    if r.status_code >= 400:
        raise QBOError(f"QBO {r.status_code}: {r.text}")
    return r.json()

