#!/usr/bin/env python3
"""Build Monday.com status cache from MCP-fetched data.

This script demonstrates the data shape used to bootstrap the Monday status cache
 and creates the cache file.

Usage:
    python scripts/build_monday_cache.py
"""

import json
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent

BOARD_ID = "0000000000"  # replace with your Monday board ID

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

# Sample bootstrap data (real cache built by refresh_monday_cache.py)
# Format: (domain_text, status_label)
RAW_ITEMS = [
    # Sample data only. Real cache is built by refresh_monday_cache.py from the
    # Monday API. Replace with your own seed values if you need a static bootstrap.
    ("example-clinic-1.com", "Active"),
    ("example-clinic-2.com", "Active"),
    ("example-clinic-3.com", "Notified to Cancel"),
    ("example-clinic-4.com", "Cancelled"),
    ("example-clinic-5.com", "Change Freeze"),
]


def clean_domain(raw: str) -> str:
    """Normalize domain: lowercase, strip protocol/www/trailing slash."""
    d = raw.strip().lower()
    d = d.replace("https://", "").replace("http://", "").rstrip("/")
    if d.startswith("www."):
        d = d[4:]
    return d


def main():
    print("Building Monday.com Accounts 3.0 cache from MCP data...")
    print(f"Board ID: {BOARD_ID}")
    print(f"Total raw items: {len(RAW_ITEMS)}")

    statuses = {}
    skipped = 0

    for domain_raw, status_raw in RAW_ITEMS:
        if not domain_raw:
            skipped += 1
            continue

        domain = clean_domain(domain_raw)
        if not domain:
            skipped += 1
            continue

        statuses[domain] = status_raw or ""

    print(f"Skipped {skipped} items with no domain")
    print(f"Domains with status: {len(statuses)}")

    # Compute counts
    counts = {"active": 0, "cancelling": 0, "cancelled": 0, "unknown": 0}
    for raw_status in statuses.values():
        mapped = STATUS_MAPPING.get(raw_status, "unknown")
        counts[mapped] = counts.get(mapped, 0) + 1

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
    main()
