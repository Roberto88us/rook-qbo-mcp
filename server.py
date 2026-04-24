"""Rook QBO MCP Server — exposes QuickBooks Online as MCP tools for Claude Code."""
import os
from typing import Optional
from datetime import datetime, date
from pathlib import Path
from dotenv import load_dotenv
from fastmcp import FastMCP

from qbo_client import query, get_entity, create_entity, update_entity, get_report, QBOError
from qbo_auth import get_valid_access_token, refresh_access_token

load_dotenv(Path(__file__).parent / ".env")

mcp = FastMCP("rook-qbo")

# ============ META TOOLS ============

@mcp.tool()
def auth_status() -> dict:
    """Check if QBO authentication is working. Returns token status and expiry."""
    try:
        token, realm = get_valid_access_token()
        return {"authenticated": True, "realm_id": realm, "environment": os.getenv("QBO_ENVIRONMENT")}
    except Exception as e:
        return {"authenticated": False, "error": str(e)}

@mcp.tool()
def company_info() -> dict:
    """Return the QBO CompanyInfo record — legal name, address, fiscal year, etc."""
    result = query("SELECT * FROM CompanyInfo")
    return result.get("CompanyInfo", [{}])[0] if result.get("CompanyInfo") else {}

# ============ BILLS ============

@mcp.tool()
def bills_list(
    status: Optional[str] = None,
    vendor_id: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    limit: int = 50,
) -> list[dict]:
    """List bills. status: 'Paid'|'Unpaid'|'Overdue'. vendor_id: QBO vendor ID. dates ISO format."""
    conditions = []
    if vendor_id:
        conditions.append(f"VendorRef = '{vendor_id}'")
    if date_from:
        conditions.append(f"TxnDate >= '{date_from}'")
    if date_to:
        conditions.append(f"TxnDate <= '{date_to}'")
    where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
    q = f"SELECT * FROM Bill{where} MAXRESULTS {min(limit, 1000)}"
    result = query(q)
    bills = result.get("Bill", [])
    if status == "Unpaid":
        bills = [b for b in bills if b.get("Balance", 0) > 0]
    elif status == "Paid":
        bills = [b for b in bills if b.get("Balance", 0) == 0]
    elif status == "Overdue":
        today = date.today().isoformat()
        bills = [b for b in bills if b.get("Balance", 0) > 0 and b.get("DueDate", "9999") < today]
    return bills

@mcp.tool()
def bills_get(bill_id: str) -> dict:
    """Get full details of a single bill by QBO ID."""
    return get_entity("Bill", bill_id)

@mcp.tool()
def bills_search(vendor_name: Optional[str] = None, min_amount: Optional[float] = None, max_amount: Optional[float] = None) -> list[dict]:
    """Search bills by vendor name (partial match) and/or amount range."""
    q = "SELECT * FROM Bill MAXRESULTS 200"
    result = query(q)
    bills = result.get("Bill", [])
    if vendor_name:
        vn_lower = vendor_name.lower()
        bills = [b for b in bills if vn_lower in (b.get("VendorRef", {}).get("name", "") or "").lower()]
    if min_amount is not None:
        bills = [b for b in bills if b.get("TotalAmt", 0) >= min_amount]
    if max_amount is not None:
        bills = [b for b in bills if b.get("TotalAmt", 0) <= max_amount]
    return bills

# ============ INVOICES (read-only) ============

@mcp.tool()
def invoices_list(
    customer_id: Optional[str] = None,
    status: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    limit: int = 50,
) -> list[dict]:
    """List invoices. status: 'Paid'|'Unpaid'|'Overdue'."""
    conditions = []
    if customer_id:
        conditions.append(f"CustomerRef = '{customer_id}'")
    if date_from:
        conditions.append(f"TxnDate >= '{date_from}'")
    if date_to:
        conditions.append(f"TxnDate <= '{date_to}'")
    where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
    q = f"SELECT * FROM Invoice{where} MAXRESULTS {min(limit, 1000)}"
    result = query(q)
    invoices = result.get("Invoice", [])
    if status == "Unpaid":
        invoices = [i for i in invoices if i.get("Balance", 0) > 0]
    elif status == "Paid":
        invoices = [i for i in invoices if i.get("Balance", 0) == 0]
    elif status == "Overdue":
        today = date.today().isoformat()
        invoices = [i for i in invoices if i.get("Balance", 0) > 0 and i.get("DueDate", "9999") < today]
    return invoices

@mcp.tool()
def invoices_get(invoice_id: str) -> dict:
    """Get full details of a single invoice."""
    return get_entity("Invoice", invoice_id)

@mcp.tool()
def invoices_search(customer_name: Optional[str] = None, min_amount: Optional[float] = None, max_amount: Optional[float] = None) -> list[dict]:
    """Search invoices by customer name (partial) and/or amount range."""
    q = "SELECT * FROM Invoice MAXRESULTS 200"
    result = query(q)
    invoices = result.get("Invoice", [])
    if customer_name:
        cn = customer_name.lower()
        invoices = [i for i in invoices if cn in (i.get("CustomerRef", {}).get("name", "") or "").lower()]
    if min_amount is not None:
        invoices = [i for i in invoices if i.get("TotalAmt", 0) >= min_amount]
    if max_amount is not None:
        invoices = [i for i in invoices if i.get("TotalAmt", 0) <= max_amount]
    return invoices

# ============ PURCHASE ORDERS ============

@mcp.tool()
def po_list(
    status: Optional[str] = None,
    vendor_id: Optional[str] = None,
    date_from: Optional[str] = None,
    limit: int = 50,
) -> list[dict]:
    """List purchase orders. status: 'Open'|'Closed'."""
    conditions = []
    if vendor_id:
        conditions.append(f"VendorRef = '{vendor_id}'")
    if date_from:
        conditions.append(f"TxnDate >= '{date_from}'")
    if status:
        conditions.append(f"POStatus = '{status}'")
    where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
    q = f"SELECT * FROM PurchaseOrder{where} MAXRESULTS {min(limit, 1000)}"
    return query(q).get("PurchaseOrder", [])

@mcp.tool()
def po_get(po_id: str) -> dict:
    """Get full details of a single PO."""
    return get_entity("PurchaseOrder", po_id)

@mcp.tool()
def po_create(vendor_id: str, line_items: list[dict], memo: Optional[str] = None) -> dict:
    """Create a new PO. line_items: list of {description, amount, account_id}. Destructive — Rook must confirm first."""
    payload = {
        "VendorRef": {"value": vendor_id},
        "Line": [
            {
                "DetailType": "AccountBasedExpenseLineDetail",
                "Amount": item["amount"],
                "Description": item.get("description", ""),
                "AccountBasedExpenseLineDetail": {"AccountRef": {"value": item["account_id"]}},
            }
            for item in line_items
        ],
    }
    if memo:
        payload["Memo"] = memo
    return create_entity("PurchaseOrder", payload)

@mcp.tool()
def po_close(po_id: str) -> dict:
    """Mark a PO as closed. Destructive — Rook must confirm first."""
    po = get_entity("PurchaseOrder", po_id)
    payload = {"Id": po_id, "SyncToken": po["SyncToken"], "POStatus": "Closed"}
    return update_entity("PurchaseOrder", payload)

# ============ TRANSACTIONS (Bank Feeds / For Review) ============

@mcp.tool()
def transactions_list_purchases(date_from: Optional[str] = None, date_to: Optional[str] = None, limit: int = 100) -> list[dict]:
    """List Purchase transactions (expenses, checks). date_from/to ISO format."""
    conditions = []
    if date_from:
        conditions.append(f"TxnDate >= '{date_from}'")
    if date_to:
        conditions.append(f"TxnDate <= '{date_to}'")
    where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
    q = f"SELECT * FROM Purchase{where} MAXRESULTS {min(limit, 1000)}"
    return query(q).get("Purchase", [])

@mcp.tool()
def transactions_list_deposits(date_from: Optional[str] = None, date_to: Optional[str] = None, limit: int = 100) -> list[dict]:
    """List Deposit transactions."""
    conditions = []
    if date_from:
        conditions.append(f"TxnDate >= '{date_from}'")
    if date_to:
        conditions.append(f"TxnDate <= '{date_to}'")
    where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
    q = f"SELECT * FROM Deposit{where} MAXRESULTS {min(limit, 1000)}"
    return query(q).get("Deposit", [])

@mcp.tool()
def transactions_list_transfers(date_from: Optional[str] = None, date_to: Optional[str] = None, limit: int = 100) -> list[dict]:
    """List Transfer transactions between accounts."""
    conditions = []
    if date_from:
        conditions.append(f"TxnDate >= '{date_from}'")
    if date_to:
        conditions.append(f"TxnDate <= '{date_to}'")
    where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
    q = f"SELECT * FROM Transfer{where} MAXRESULTS {min(limit, 1000)}"
    return query(q).get("Transfer", [])

# ============ REPORTS ============

@mcp.tool()
def report_balance_sheet(as_of_date: Optional[str] = None) -> dict:
    """Balance sheet snapshot. as_of_date ISO format; defaults to today."""
    params = {"as_of_date": as_of_date} if as_of_date else {}
    return get_report("BalanceSheet", params)

@mcp.tool()
def report_pnl(date_from: str, date_to: str) -> dict:
    """Profit and Loss report for a date range."""
    return get_report("ProfitAndLoss", {"start_date": date_from, "end_date": date_to})

@mcp.tool()
def report_ar_aging(as_of_date: Optional[str] = None) -> dict:
    """Accounts receivable aging summary."""
    params = {"as_of_date": as_of_date} if as_of_date else {}
    return get_report("AgedReceivables", params)

@mcp.tool()
def report_ap_aging(as_of_date: Optional[str] = None) -> dict:
    """Accounts payable aging summary — who you owe and how old."""
    params = {"as_of_date": as_of_date} if as_of_date else {}
    return get_report("AgedPayables", params)

# ============ REFERENCE DATA ============

@mcp.tool()
def vendors_list(limit: int = 100) -> list[dict]:
    """List all vendors."""
    return query(f"SELECT * FROM Vendor MAXRESULTS {min(limit, 1000)}").get("Vendor", [])

@mcp.tool()
def customers_list(limit: int = 100) -> list[dict]:
    """List all customers."""
    return query(f"SELECT * FROM Customer MAXRESULTS {min(limit, 1000)}").get("Customer", [])

@mcp.tool()
def accounts_list(account_type: Optional[str] = None, limit: int = 200) -> list[dict]:
    """List chart of accounts. Optional filter by AccountType (e.g., 'Expense', 'Income', 'Bank')."""
    where = f" WHERE AccountType = '{account_type}'" if account_type else ""
    return query(f"SELECT * FROM Account{where} MAXRESULTS {min(limit, 1000)}").get("Account", [])

@mcp.tool()
def vendors_search(name: str) -> list[dict]:
    """Search vendors by name (partial match, case-insensitive)."""
    result = query(f"SELECT * FROM Vendor MAXRESULTS 500").get("Vendor", [])
    nl = name.lower()
    return [v for v in result if nl in (v.get("DisplayName", "") or "").lower()]

@mcp.tool()
def customers_search(name: str) -> list[dict]:
    """Search customers by name (partial match)."""
    result = query(f"SELECT * FROM Customer MAXRESULTS 500").get("Customer", [])
    nl = name.lower()
    return [c for c in result if nl in (c.get("DisplayName", "") or "").lower()]

# ============ ENTRY POINT ============

if __name__ == "__main__":
    port = int(os.getenv("QBO_MCP_PORT", "8765"))
    # Port 8765 also used by OAuth callback during onboarding — run on 8766 for MCP serve
    mcp_port = port + 1
    print(f"▶ Rook QBO MCP listening on http://localhost:{mcp_port}")
    mcp.run(transport="http", host="127.0.0.1", port=mcp_port)
