# YNAB MCP Server

An [MCP](https://modelcontextprotocol.io) server that exposes [YNAB](https://www.ynab.com) (You Need A Budget) to AI assistants. Built with [FastMCP](https://github.com/jlowin/fastmcp).

## Tools

| Tool | Description |
|------|-------------|
| `list_budgets` | List all budgets for the authenticated user (call this first to get a `budget_id`). |
| `get_month_summary` | Income, budgeted, activity and to-be-budgeted for a given month. |
| `list_category_groups` | Category groups with budgeted/spent/balance for the current month. |
| `list_accounts` | On-budget accounts (credit cards, checking, savings, …). |
| `create_installment_purchase` | Split a purchase into N monthly installments (parcelas) as transactions and scheduled transactions. |

## Requirements

- Python 3.12+
- A YNAB Personal Access Token — create one at https://app.ynab.com/settings/developer

## Setup

```bash
pip install -r requirements.txt
# or, as an installable package:
pip install -e .
```

Set your token:

```bash
export YNAB_ACCESS_TOKEN=your_token_here
```

## Running

```bash
python mcp_ynab.py
```

## Using with Claude / MCP clients

Add to your `mcp.json`:

```json
{
  "mcpServers": {
    "ynab": {
      "command": "python",
      "args": ["/Users/cezar.zaleski/workspace/ynab-mcp/mcp_ynab.py"],
      "env": {
        "YNAB_ACCESS_TOKEN": "your_token_here"
      }
    }
  }
}
```

## Notes

- All YNAB amounts are stored in **milliunits** (1000 = 1.00 in the budget currency); the server converts to decimal values in its responses.
- `create_installment_purchase` creates future-dated parcels as scheduled transactions and past/today parcels as regular transactions. It is **not idempotent** — calling it twice creates duplicates. Each parcel memo is tagged `[Parcelado i/N] {description}` for later lookup.
