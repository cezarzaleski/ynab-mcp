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

## Usage example

Once the server is configured in your MCP client, you can ask the assistant in natural language:

> **You:** Quais são meus orçamentos no YNAB?
>
> **Assistant:** *(calls `list_budgets`)*
> You have 1 budget: **Orçamento Pessoal** (BRL) — id `a1b2c3d4-...`.

> **You:** Como está o resumo do mês atual?
>
> **Assistant:** *(calls `get_month_summary` with that budget and `month="current"`)*
> May 2026 — income R$ 8,500.00, budgeted R$ 7,200.00, spent R$ 4,310.00, to be budgeted R$ 1,300.00.

> **You:** Comprei uma geladeira de R$ 3.000 em 10x no cartão Nubank, primeira parcela em junho.
>
> **Assistant:** *(calls `list_accounts` to resolve "Nubank" → account_id, then `create_installment_purchase`)*
> Created 10 installments of R$ 300.00 starting 2026-06-01. The first 9 are scheduled transactions (future-dated) and tagged `[Parcelado i/10] Geladeira`.

### Calling a tool directly

The tools can also be invoked programmatically by an MCP client. Example arguments for `create_installment_purchase`:

```json
{
  "budget_id": "last-used",
  "account_id": "a1b2c3d4-0000-0000-0000-000000000000",
  "total_amount": 3000.00,
  "installments": 10,
  "first_month": "2026-06",
  "description": "Geladeira",
  "payee_name": "Fast Shop"
}
```

## Notes

- All YNAB amounts are stored in **milliunits** (1000 = 1.00 in the budget currency); the server converts to decimal values in its responses.
- `create_installment_purchase` creates future-dated parcels as scheduled transactions and past/today parcels as regular transactions. It is **not idempotent** — calling it twice creates duplicates. Each parcel memo is tagged `[Parcelado i/N] {description}` for later lookup.
