import calendar
import os
from datetime import date

import httpx
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
# We read the token from an environment variable — never hardcode secrets.
# Set YNAB_ACCESS_TOKEN in your mcp.json or shell before running.
YNAB_TOKEN = os.environ.get("YNAB_ACCESS_TOKEN")
YNAB_BASE_URL = "https://api.ynab.com/v1"

# ---------------------------------------------------------------------------
# Server
# ---------------------------------------------------------------------------
mcp = FastMCP("YNAB MCP Server")


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------
async def _get(path: str) -> dict:
    """
    Reusable async HTTP GET against the YNAB API.
    Raises ToolError on missing token or non-200 responses.
    """
    if not YNAB_TOKEN:
        raise ToolError(
            "YNAB_ACCESS_TOKEN is not set. "
            "Add it to the env section of your mcp.json."
        )

    async with httpx.AsyncClient() as client:
        response = await client.get(
            f"{YNAB_BASE_URL}{path}",
            headers={"Authorization": f"Bearer {YNAB_TOKEN}"},
        )

    if response.status_code != 200:
        raise ToolError(
            f"YNAB API returned {response.status_code}: {response.text}"
        )

    return response.json()


async def _post(path: str, body: dict) -> dict:
    """
    Reusable async HTTP POST against the YNAB API.
    Treats 200/201 as success; anything else is a ToolError.
    """
    if not YNAB_TOKEN:
        raise ToolError(
            "YNAB_ACCESS_TOKEN is not set. "
            "Add it to the env section of your mcp.json."
        )

    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{YNAB_BASE_URL}{path}",
            headers={"Authorization": f"Bearer {YNAB_TOKEN}"},
            json=body,
        )

    if response.status_code not in (200, 201):
        raise ToolError(
            f"YNAB API returned {response.status_code}: {response.text}"
        )

    return response.json()


# ---------------------------------------------------------------------------
# Pure helpers for installment scheduling
# ---------------------------------------------------------------------------
def _parse_first_month(value: str) -> date:
    """Parse 'YYYY-MM' (day defaults to 1) or 'YYYY-MM-DD' into a date."""
    parts = value.strip().split("-")
    if len(parts) == 2:
        year, month = parts
        day = "1"
    elif len(parts) == 3:
        year, month, day = parts
    else:
        raise ValueError(
            f"first_month must be 'YYYY-MM' or 'YYYY-MM-DD', got {value!r}"
        )
    return date(int(year), int(month), int(day))


def _installment_dates(first: date, n: int) -> list[date]:
    """
    N monthly dates starting at `first`, preserving the day-of-month and
    clamping to the last valid day of short months (Jan 31 -> Feb 28/29).
    """
    target_day = first.day
    out = []
    for i in range(n):
        year = first.year + (first.month - 1 + i) // 12
        month = (first.month - 1 + i) % 12 + 1
        last_day = calendar.monthrange(year, month)[1]
        out.append(date(year, month, min(target_day, last_day)))
    return out


def _split_amount(total_milli: int, n: int) -> list[int]:
    """
    Split total into n integer milliunit parts. Any remainder lands on the
    last part so sum(parts) == total_milli exactly.
    """
    base, remainder = divmod(total_milli, n)
    parts = [base] * n
    parts[-1] += remainder
    return parts


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------
@mcp.tool
async def list_budgets() -> list[dict]:
    """
    List all YNAB budgets available for the authenticated user.
    Always call this first to discover the budget_id needed by other tools.
    """
    data = await _get("/budgets")
    return [
        {"id": b["id"], "name": b["name"], "currency": b["currency_format"]["iso_code"]}
        for b in data["data"]["budgets"]
    ]


@mcp.tool
async def get_month_summary(budget_id: str, month: str = "current") -> dict:
    """
    Get the financial summary for a specific month of a YNAB budget.
    Returns total income, budgeted amount, spending and remaining balance.
    Use 'current' for the current month or provide a date in YYYY-MM-DD format (e.g. '2026-04-01').
    """
    path = f"/budgets/{budget_id}/months/{month}"
    data = await _get(path)
    m = data["data"]["month"]

    # YNAB stores all amounts in milliunits (1000 = $1.00), so we divide by 1000
    return {
        "month": m["month"],
        "income": m["income"] / 1000,
        "budgeted": m["budgeted"] / 1000,
        "activity": m["activity"] / 1000,      # actual spending (negative = spent)
        "to_be_budgeted": m["to_be_budgeted"] / 1000,
        "note": m.get("note"),
    }


@mcp.tool
async def list_category_groups(budget_id: str) -> list[dict]:
    """
    List all category groups in a YNAB budget with budgeted vs spent amounts for the current month.
    Excludes hidden categories and internal YNAB system groups.
    Use this to understand how spending is distributed across budget categories.
    """
    data = await _get(f"/budgets/{budget_id}/categories")
    groups = []

    # YNAB has internal groups that are not real budget categories
    INTERNAL_GROUPS = {"Internal Master Category", "Credit Card Payments"}

    for group in data["data"]["category_groups"]:
        # Skip YNAB internal groups and hidden/deleted groups
        if group.get("hidden") or group.get("deleted") or group["name"] in INTERNAL_GROUPS:
            continue

        categories = [
            {
                "name": c["name"],
                "budgeted": c["budgeted"] / 1000,
                "activity": c["activity"] / 1000,
                "balance": c["balance"] / 1000,
            }
            for c in group["categories"]
            if not c.get("hidden") and not c.get("deleted")
        ]

        if categories:
            groups.append({
                "group_name": group["name"],
                "categories": categories,
            })

    return groups


@mcp.tool
async def list_accounts(budget_id: str = "last-used") -> list[dict]:
    """
    List on-budget accounts for a YNAB budget (credit cards, checking, savings, etc.).
    Call this before create_installment_purchase so the user can choose which
    account will be charged by name instead of pasting a UUID.
    Closed and deleted accounts are omitted.
    Use 'last-used' (the default) to target the most recently used budget
    without needing its UUID.
    """
    data = await _get(f"/budgets/{budget_id}/accounts")
    return [
        {
            "id": a["id"],
            "name": a["name"],
            "type": a["type"],
            "on_budget": a["on_budget"],
        }
        for a in data["data"]["accounts"]
        if not a.get("closed") and not a.get("deleted")
    ]


@mcp.tool
async def create_installment_purchase(
    budget_id: str,
    account_id: str,
    total_amount: float,
    installments: int,
    first_month: str,
    description: str,
    payee_name: str | None = None,
    category_id: str | None = None,
) -> dict:
    """
    Create an installment (parcelada) purchase in YNAB as N independent transactions.

    Splits `total_amount` into `installments` equal monthly parts (any rounding
    remainder lands on the last parcel so the sum matches `total_amount` exactly).
    For each parcel, the target date is the same day-of-month across months,
    clamped to the last valid day in short months (e.g. Feb 28/29).

    Parcels with a date in the FUTURE are created as scheduled transactions
    (frequency="never"). Parcels with a date that is TODAY or in the PAST are
    created as regular transactions — YNAB rejects the inverse on each endpoint.

    Every parcel's memo is tagged as "[Parcelado i/N] {description}" so the set
    can be found or cleaned up by memo prefix later. No idempotency: calling
    twice with the same inputs will create duplicates.

    Use list_accounts() first to discover the account_id from a human-readable
    name; budget_id accepts "last-used" to skip the budget UUID lookup.

    Args:
        budget_id: YNAB budget/plan id (get it from list_budgets).
        account_id: UUID of the account that will be charged (e.g. credit card).
        total_amount: Total purchase amount in the plan's currency (positive).
        installments: Number of parcels (must be >= 2).
        first_month: First parcel date as 'YYYY-MM' (day defaults to 1) or 'YYYY-MM-DD'.
        description: Short label for the purchase, shown in every parcel memo.
        payee_name: Optional payee name; YNAB will resolve or create the payee.
        category_id: Optional YNAB category UUID (Credit Card Payment categories are rejected).

    Returns:
        Dict with the split plan plus `created` (parcels successfully posted)
        and `failed` (per-parcel errors). Raises ToolError only if zero parcels
        were created.
    """
    if installments < 2:
        raise ToolError("installments must be >= 2")
    if total_amount <= 0:
        raise ToolError("total_amount must be a positive number")
    if not description or not description.strip():
        raise ToolError("description must be a non-empty string")

    try:
        first = _parse_first_month(first_month)
    except ValueError as e:
        raise ToolError(str(e))

    total_milli = round(total_amount * 1000)
    amounts_milli = _split_amount(total_milli, installments)
    dates = _installment_dates(first, installments)
    today = date.today()

    created: list[dict] = []
    failed: list[dict] = []

    for i, (d, amount_milli) in enumerate(zip(dates, amounts_milli), start=1):
        memo = f"[Parcelado {i}/{installments}] {description.strip()}"
        tx_body = {
            "account_id": account_id,
            "date": d.isoformat(),
            "amount": -amount_milli,  # outflow
            "payee_name": payee_name,
            "category_id": category_id,
            "memo": memo,
            "cleared": "uncleared",
            "approved": True,
        }

        try:
            if d > today:
                tx_body["frequency"] = "never"
                data = await _post(
                    f"/budgets/{budget_id}/scheduled_transactions",
                    {"scheduled_transaction": tx_body},
                )
                tx_id = data["data"]["scheduled_transaction"]["id"]
                kind = "scheduled"
            else:
                data = await _post(
                    f"/budgets/{budget_id}/transactions",
                    {"transaction": tx_body},
                )
                tx_id = data["data"]["transaction"]["id"]
                kind = "transaction"

            created.append({
                "index": i,
                "date": d.isoformat(),
                "amount": -amount_milli / 1000,
                "id": tx_id,
                "kind": kind,
            })
        except ToolError as e:
            failed.append({
                "index": i,
                "date": d.isoformat(),
                "error": str(e),
            })

    if not created:
        raise ToolError(
            f"No parcels were created. First error: {failed[0]['error'] if failed else 'unknown'}"
        )

    return {
        "total_amount": total_amount,
        "installments": installments,
        "installment_amount": amounts_milli[0] / 1000,
        "last_installment_amount": amounts_milli[-1] / 1000,
        "created": created,
        "failed": failed,
    }


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    mcp.run()
