#!/usr/bin/env python3
"""Refresh Monday.com Accounts 3.0 board cache.

Fetches all items from the Accounts 3.0 board and saves domain -> status
mappings to data/monday-status-cache.json.

Usage:
    python scripts/refresh_monday_cache.py
"""

import asyncio
import json
import sys
from datetime import date
from pathlib import Path

# Ensure project root is on sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from core.config import ToolkitConfig
from skills.monday.client import get_monday_client

# Board configuration
BOARD_ID = "0000000000"  # replace with your Monday board ID
DOMAIN_COLUMN = "text_xxxxxxxxx"  # replace with your domain column ID
STATUS_COLUMN = "color_xxxxxxxxx"  # replace with your status column ID
PAGE_LIMIT = 500

# Status mapping (raw Monday label -> normalized)
STATUS_MAPPING = {
    "Active": "active",
    "Implementation": "active",
    "Live - In Redesign": "active",
    "Change Freeze": "active",
    "PPC only Live": "active",
    "Other Services": "active",
    "Notified to Cancel": "cancelling",
    "Stop Work": "cancelling",
    "Site Lock": "cancelling",
    "Collections/Site Lock": "cancelling",
    "Stalled": "cancelling",
    "Cancelled": "cancelled",
    "Terminated": "cancelled",
    "Did Not Launch": "cancelled",
}

ITEMS_PAGE_QUERY = """
query ($boardId: [ID!]!, $limit: Int!, $cursor: String) {
  boards(ids: $boardId) {
    items_page(limit: $limit, cursor: $cursor) {
      cursor
      items {
        id
        name
        column_values(ids: ["%s", "%s"]) {
          id
          text
        }
      }
    }
  }
}
""" % (DOMAIN_COLUMN, STATUS_COLUMN)


async def fetch_all_items(client) -> list[dict]:
    """Fetch all items from the board, paginating with cursor."""
    all_items = []
    cursor = None
    page = 0

    while True:
        page += 1
        variables = {"boardId": [BOARD_ID], "limit": PAGE_LIMIT}
        if cursor:
            variables["cursor"] = cursor

        print(f"  Fetching page {page} (cursor: {'yes' if cursor else 'initial'})...")
        result = await client.query(ITEMS_PAGE_QUERY, variables)

        boards = result.get("data", {}).get("boards", [])
        if not boards:
            print("  ERROR: No board data returned.")
            break

        items_page = boards[0].get("items_page", {})
        items = items_page.get("items", [])
        all_items.extend(items)
        print(f"  Got {len(items)} items (total: {len(all_items)})")

        cursor = items_page.get("cursor")
        if not cursor or not items:
            break

    return all_items


def parse_items(items: list[dict]) -> dict[str, str]:
    """Extract domain -> raw status from items."""
    statuses = {}
    skipped = 0

    for item in items:
        domain = None
        status = None

        for col in item.get("column_values", []):
            if col["id"] == DOMAIN_COLUMN:
                domain = (col.get("text") or "").strip().lower()
            elif col["id"] == STATUS_COLUMN:
                status = (col.get("text") or "").strip()

        if not domain:
            skipped += 1
            continue

        # Clean domain: strip protocol, trailing slash, www
        domain = domain.replace("https://", "").replace("http://", "").rstrip("/")
        if domain.startswith("www."):
            domain = domain[4:]

        if domain:
            statuses[domain] = status or ""

    if skipped:
        print(f"  Skipped {skipped} items with no domain value")

    return statuses


def compute_status_counts(statuses: dict[str, str]) -> dict[str, int]:
    """Count items by normalized status category."""
    counts = {"active": 0, "cancelling": 0, "cancelled": 0, "unknown": 0}
    for raw_status in statuses.values():
        mapped = STATUS_MAPPING.get(raw_status, "unknown")
        counts[mapped] = counts.get(mapped, 0) + 1
    return counts


async def main():
    print("Refreshing Monday.com Accounts 3.0 cache...")
    print(f"Board ID: {BOARD_ID}")
    print()

    # Load .env via ToolkitConfig
    print("Loading configuration...")
    try:
        ToolkitConfig(root_dir=PROJECT_ROOT)
    except Exception as e:
        print(f"  Warning: Config load issue: {e}")

    # Get Monday client
    client = get_monday_client()
    if client is None:
        print("ERROR: MONDAY_API_TOKEN is not set in .env")
        print("Please add MONDAY_API_TOKEN=<your-token> to .env")
        sys.exit(1)

    # Fetch all items
    print("\nFetching items from Monday.com...")
    items = await fetch_all_items(client)
    print(f"\nTotal items fetched: {len(items)}")

    # Parse domain -> status
    print("\nParsing items...")
    statuses = parse_items(items)
    print(f"Domains with status: {len(statuses)}")

    # Compute counts
    counts = compute_status_counts(statuses)

    # Build output
    cache = {
        "updated": str(date.today()),
        "board_id": BOARD_ID,
        "total_items": len(statuses),
        "status_counts": counts,
        "statuses": dict(sorted(statuses.items())),
    }

    # Write cache file
    output_path = PROJECT_ROOT / "data" / "monday-status-cache.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(cache, indent=2) + "\n", encoding="utf-8")

    # Summary
    print(f"\nCache written to: {output_path}")
    print(f"  Updated:    {cache['updated']}")
    print(f"  Total:      {cache['total_items']} domains")
    print(f"  Active:     {counts.get('active', 0)}")
    print(f"  Cancelling: {counts.get('cancelling', 0)}")
    print(f"  Cancelled:  {counts.get('cancelled', 0)}")
    print(f"  Unknown:    {counts.get('unknown', 0)}")
    print("\nDone.")


if __name__ == "__main__":
    asyncio.run(main())
