# Rook QBO MCP

Model Context Protocol server for QuickBooks Online. Exposes QBO as native tools to Claude Code and other MCP-compatible clients.

## Tools
24 tools across: bills, invoices, purchase orders, transactions, reports (Balance Sheet, P&L, AR Aging, AP Aging), reference data (vendors, customers, accounts).

## Stack
- Python 3.12+
- FastMCP 3.2+
- Intuit QBO REST v3 API
- OAuth2 with encrypted token storage
- launchd auto-start on macOS

## Install
1. Clone
2. `python3 -m venv .venv && source .venv/bin/activate`
3. `pip install -r requirements.txt`
4. Copy `.env.example` to `.env`, fill in Intuit credentials
5. `python qbo_auth.py` for OAuth onboarding
6. `python server.py` to run

## License
All rights reserved.
