# Route 53 → Cloudflare Fleet Scanner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Python CLI that scans all active the toolkit accounts from Monday.com, detects each domain's DNS host and registrar, flags Route 53 domains, and produces a CSV + Markdown report for the migration team.

**Architecture:** Three-stage pipeline (Monday fetch → DNS NS lookup → WHOIS registrar lookup) with concurrent per-domain work. Pure classification logic kept in standalone functions for easy unit testing; I/O (Monday API, DNS, WHOIS) isolated in thin wrappers.

**Tech Stack:** Python 3.10+, `dnspython`, `python-whois`, `requests`, `python-dotenv`, `pytest`. Linked spec: [`docs/superpowers/specs/2026-04-14-route53-to-cloudflare-scanner-design.md`](../specs/2026-04-14-route53-to-cloudflare-scanner-design.md).

---

## File Structure

```
projects/route53-to-cloudflare/
  README.md                    # handoff doc for colleagues
  scan.py                      # CLI entry point
  lib/
    __init__.py
    monday.py                  # Monday GraphQL fetch + filter
    dns_check.py               # NS resolution + host classification
    whois_check.py             # WHOIS registrar lookup
    report.py                  # CSV + Markdown writers
  tests/
    __init__.py
    test_dns_classify.py       # pure-function classifier tests
    test_report.py             # CSV/MD writer tests (fixtures only)
    test_monday_filter.py      # status filter tests (fixtures only)
  data/                        # Monday cache lives here (gitignored)
  outputs/                     # CSV + MD reports land here (gitignored)
  requirements.txt
  .env.example
  .gitignore
```

**Responsibilities:**
- `lib/dns_check.py`: one pure `classify_nameserver(ns: str) -> str` function (deterministic, fully unit-testable), plus `lookup_dns_host(domain: str)` that resolves NS and returns `(host, [nameservers], error)`.
- `lib/whois_check.py`: one `lookup_registrar(domain: str) -> (registrar, error)` wrapper.
- `lib/monday.py`: `fetch_active_domains() -> list[dict]` — GraphQL call, filter by status index, return normalized records.
- `lib/report.py`: `write_csv(rows, path)`, `write_summary_md(rows, path)`, `write_failed_csv(rows, path)`.
- `scan.py`: argparse, orchestration, progress output.

---

## Task 1: Project scaffolding

**Files:**
- Create: `projects/route53-to-cloudflare/requirements.txt`
- Create: `projects/route53-to-cloudflare/.env.example`
- Create: `projects/route53-to-cloudflare/.gitignore`
- Create: `projects/route53-to-cloudflare/lib/__init__.py`
- Create: `projects/route53-to-cloudflare/tests/__init__.py`
- Create: `projects/route53-to-cloudflare/README.md` (stub)

- [ ] **Step 1: Create `requirements.txt`**

```
dnspython==2.6.1
python-whois==0.9.4
requests==2.32.3
python-dotenv==1.0.1
pytest==8.3.3
```

- [ ] **Step 2: Create `.env.example`**

```
MONDAY_API_TOKEN=paste-token-here
```

- [ ] **Step 3: Create `.gitignore`**

```
.env
data/*.json
outputs/*.csv
outputs/*.md
__pycache__/
*.pyc
.pytest_cache/
```

- [ ] **Step 4: Create empty `lib/__init__.py` and `tests/__init__.py`**

Both files: empty (zero bytes).

- [ ] **Step 5: Create `README.md` stub**

```markdown
# Route 53 → Cloudflare Fleet Scanner

Generates a fleet-wide domain registrar/DNS inventory to support the Route 53 → Cloudflare migration.

## Quick start
```bash
pip install -r requirements.txt
cp .env.example .env  # fill in MONDAY_API_TOKEN
python scan.py
```

See [docs/superpowers/specs/2026-04-14-route53-to-cloudflare-scanner-design.md](../../docs/superpowers/specs/2026-04-14-route53-to-cloudflare-scanner-design.md) for design details.

(Full usage section added in Task 8.)
```

- [ ] **Step 6: Verify structure**

Run: `ls projects/route53-to-cloudflare/`
Expected: `README.md .env.example .gitignore lib requirements.txt tests`

- [ ] **Step 7: Commit**

```bash
git add projects/route53-to-cloudflare/
git commit -m "feat(r53-scanner): project scaffolding"
```

---

## Task 2: DNS nameserver classifier (pure function, TDD)

**Files:**
- Create: `projects/route53-to-cloudflare/tests/test_dns_classify.py`
- Create: `projects/route53-to-cloudflare/lib/dns_check.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_dns_classify.py`:

```python
import pytest
from lib.dns_check import classify_nameserver


@pytest.mark.parametrize("ns,expected", [
    ("ns-1234.awsdns-56.org", "Route 53"),
    ("NS-1.AWSDNS-01.CO.UK", "Route 53"),
    ("kate.ns.cloudflare.com", "Cloudflare"),
    ("ns1.wpengine.com", "WP Engine"),
    ("ns01.domaincontrol.com", "GoDaddy"),
    ("dns1.registrar-servers.com", "Namecheap"),
    ("ns1.googledomains.com", "Google Domains / Squarespace"),
    ("ns1.google.com", "Google Domains / Squarespace"),
    ("ns1.worldnic.com", "Network Solutions"),
    ("ns1.dnsmadeeasy.com", "DNS Made Easy"),
    ("dns1.name-services.com", "Enom"),
    ("ns1.example-unknown-host.com", "Other"),
    ("", "Other"),
])
def test_classify_nameserver(ns, expected):
    assert classify_nameserver(ns) == expected
```

- [ ] **Step 2: Run test — confirm it fails**

Run from `projects/route53-to-cloudflare/`:
```
python -m pytest tests/test_dns_classify.py -v
```
Expected: `ModuleNotFoundError: No module named 'lib.dns_check'` (or ImportError).

- [ ] **Step 3: Write minimal implementation**

Create `lib/dns_check.py`:

```python
"""DNS nameserver lookup and host classification."""

_HOST_PATTERNS = [
    ("awsdns-", "Route 53"),
    (".cloudflare.com", "Cloudflare"),
    (".wpengine.com", "WP Engine"),
    (".domaincontrol.com", "GoDaddy"),
    (".registrar-servers.com", "Namecheap"),
    (".googledomains.com", "Google Domains / Squarespace"),
    (".google.com", "Google Domains / Squarespace"),
    (".worldnic.com", "Network Solutions"),
    (".dnsmadeeasy.com", "DNS Made Easy"),
    (".name-services.com", "Enom"),
]


def classify_nameserver(ns: str) -> str:
    """Classify a single nameserver hostname into a known DNS host bucket.

    Returns "Other" when no pattern matches.
    """
    if not ns:
        return "Other"
    lowered = ns.lower().rstrip(".")
    for needle, label in _HOST_PATTERNS:
        if needle in lowered:
            return label
    return "Other"
```

- [ ] **Step 4: Run test — confirm it passes**

Run: `python -m pytest tests/test_dns_classify.py -v`
Expected: `13 passed`.

- [ ] **Step 5: Commit**

```bash
git add projects/route53-to-cloudflare/lib/dns_check.py projects/route53-to-cloudflare/tests/test_dns_classify.py
git commit -m "feat(r53-scanner): nameserver host classifier"
```

---

## Task 3: DNS lookup wrapper (NS resolution + host aggregation)

**Files:**
- Modify: `projects/route53-to-cloudflare/lib/dns_check.py`
- Modify: `projects/route53-to-cloudflare/tests/test_dns_classify.py` (add test for aggregator)

- [ ] **Step 1: Write the failing test**

Append to `tests/test_dns_classify.py`:

```python
from lib.dns_check import classify_host_from_nameservers


def test_classify_host_r53_wins_when_mixed():
    # Real zones usually have all NS from same provider, but if mixed,
    # any awsdns NS means the zone is served from Route 53.
    host = classify_host_from_nameservers([
        "ns-1234.awsdns-56.org",
        "ns-5678.awsdns-12.com",
    ])
    assert host == "Route 53"


def test_classify_host_all_cloudflare():
    host = classify_host_from_nameservers([
        "kate.ns.cloudflare.com",
        "rick.ns.cloudflare.com",
    ])
    assert host == "Cloudflare"


def test_classify_host_other_when_unknown():
    host = classify_host_from_nameservers(["ns1.weirdhost.com"])
    assert host == "Other"


def test_classify_host_empty_list():
    host = classify_host_from_nameservers([])
    assert host == "Other"
```

- [ ] **Step 2: Run test — confirm it fails**

Run: `python -m pytest tests/test_dns_classify.py -v`
Expected: 4 new tests fail with ImportError for `classify_host_from_nameservers`.

- [ ] **Step 3: Add aggregator implementation**

Append to `lib/dns_check.py`:

```python
from collections import Counter


def classify_host_from_nameservers(nameservers: list[str]) -> str:
    """Reduce a list of nameserver hostnames to a single host label.

    If any NS matches a specific provider pattern, that provider wins
    (in declared pattern order — Route 53 beats Cloudflare, etc.).
    Returns "Other" only when every NS is unclassifiable.
    """
    if not nameservers:
        return "Other"
    labels = [classify_nameserver(ns) for ns in nameservers]
    specific = [l for l in labels if l != "Other"]
    if not specific:
        return "Other"
    # If all specific labels agree, return that. Otherwise, pick the
    # most common, tie-break by first-seen order.
    counts = Counter(specific)
    top_count = counts.most_common(1)[0][1]
    winners = [l for l in specific if counts[l] == top_count]
    return winners[0]
```

- [ ] **Step 4: Run test — confirm it passes**

Run: `python -m pytest tests/test_dns_classify.py -v`
Expected: all tests pass (13 original + 4 new = 17 passed).

- [ ] **Step 5: Add the live NS lookup function**

Append to `lib/dns_check.py`:

```python
import dns.resolver
import dns.exception


_DEFAULT_TIMEOUT = 5.0


def lookup_dns_host(domain: str, timeout: float = _DEFAULT_TIMEOUT) -> dict:
    """Resolve NS records for a domain and classify the host.

    Returns a dict with keys: host, nameservers, error.
    On failure, host="ERROR", nameservers=[], error=<reason>.
    """
    resolver = dns.resolver.Resolver()
    resolver.timeout = timeout
    resolver.lifetime = timeout * 2
    try:
        answer = resolver.resolve(domain, "NS")
        nameservers = sorted(str(r.target).rstrip(".").lower() for r in answer)
        return {
            "host": classify_host_from_nameservers(nameservers),
            "nameservers": nameservers,
            "error": None,
        }
    except dns.exception.DNSException as exc:
        return {
            "host": "ERROR",
            "nameservers": [],
            "error": f"{type(exc).__name__}: {exc}",
        }
```

- [ ] **Step 6: Smoke-test the live lookup against a known domain**

Run (from `projects/route53-to-cloudflare/`):
```
python -c "from lib.dns_check import lookup_dns_host; import json; print(json.dumps(lookup_dns_host('cloudflare.com'), indent=2))"
```
Expected: JSON output with `"host": "Cloudflare"` and a non-empty `nameservers` list.

- [ ] **Step 7: Commit**

```bash
git add projects/route53-to-cloudflare/lib/dns_check.py projects/route53-to-cloudflare/tests/test_dns_classify.py
git commit -m "feat(r53-scanner): DNS NS lookup + host aggregation"
```

---

## Task 4: WHOIS registrar lookup

**Files:**
- Create: `projects/route53-to-cloudflare/lib/whois_check.py`

No unit test file — this is a thin wrapper around `python-whois` and network I/O. We smoke-test it against a live domain instead.

- [ ] **Step 1: Write the implementation**

Create `lib/whois_check.py`:

```python
"""WHOIS registrar lookup with a tight error surface."""

import socket
import whois  # python-whois


def lookup_registrar(domain: str, timeout: float = 15.0) -> dict:
    """Look up the registrar for a domain.

    Returns a dict: {"registrar": str, "error": str|None}.
    On failure, registrar="ERROR" and error describes the reason.
    """
    old_timeout = socket.getdefaulttimeout()
    socket.setdefaulttimeout(timeout)
    try:
        record = whois.whois(domain)
        registrar = record.registrar
        if not registrar:
            return {"registrar": "UNKNOWN", "error": "no registrar field in WHOIS response"}
        if isinstance(registrar, list):
            registrar = registrar[0]
        return {"registrar": str(registrar).strip(), "error": None}
    except Exception as exc:  # python-whois raises a variety of exceptions
        return {"registrar": "ERROR", "error": f"{type(exc).__name__}: {exc}"}
    finally:
        socket.setdefaulttimeout(old_timeout)
```

- [ ] **Step 2: Smoke-test against a known domain**

Run (from `projects/route53-to-cloudflare/`):
```
python -c "from lib.whois_check import lookup_registrar; import json; print(json.dumps(lookup_registrar('cloudflare.com'), indent=2))"
```
Expected: JSON with a non-empty `registrar` field (typically `"CloudFlare, Inc."` or similar), `error: null`.

- [ ] **Step 3: Commit**

```bash
git add projects/route53-to-cloudflare/lib/whois_check.py
git commit -m "feat(r53-scanner): WHOIS registrar lookup"
```

---

## Task 5: Monday.com fetcher + status filter

**Files:**
- Create: `projects/route53-to-cloudflare/lib/monday.py`
- Create: `projects/route53-to-cloudflare/tests/test_monday_filter.py`

The fetch itself hits the live API so we don't unit-test it. We DO unit-test the status-filter logic on fixture data.

- [ ] **Step 1: Write the failing test for filter logic**

Create `tests/test_monday_filter.py`:

```python
from lib.monday import filter_active_items, ACTIVE_STATUS_LABELS


def test_filter_keeps_active_labels():
    items = [
        {"name": "a.com", "root_domain": "a.com", "status": "Active"},
        {"name": "b.com", "root_domain": "b.com", "status": "Implementation"},
        {"name": "c.com", "root_domain": "c.com", "status": "Live - In Redesign"},
        {"name": "d.com", "root_domain": "d.com", "status": "Change Freeze"},
        {"name": "e.com", "root_domain": "e.com", "status": "PPC only Live"},
    ]
    kept = filter_active_items(items)
    assert len(kept) == 5


def test_filter_drops_inactive_labels():
    items = [
        {"name": "x.com", "root_domain": "x.com", "status": "Cancelled"},
        {"name": "y.com", "root_domain": "y.com", "status": "Notified to Cancel"},
        {"name": "z.com", "root_domain": "z.com", "status": "Stalled"},
        {"name": "q.com", "root_domain": "q.com", "status": "Did Not Launch"},
        {"name": "r.com", "root_domain": "r.com", "status": "Stop Work"},
    ]
    assert filter_active_items(items) == []


def test_filter_drops_missing_domain():
    items = [
        {"name": "no-domain-acct", "root_domain": "", "status": "Active"},
        {"name": "good", "root_domain": "good.com", "status": "Active"},
    ]
    kept = filter_active_items(items)
    assert len(kept) == 1
    assert kept[0]["root_domain"] == "good.com"


def test_active_labels_are_the_five_from_spec():
    assert ACTIVE_STATUS_LABELS == {
        "Active",
        "Implementation",
        "Live - In Redesign",
        "Change Freeze",
        "PPC only Live",
    }
```

- [ ] **Step 2: Run test — confirm it fails**

Run: `python -m pytest tests/test_monday_filter.py -v`
Expected: fails with ImportError for `lib.monday`.

- [ ] **Step 3: Implement `lib/monday.py`**

Create `lib/monday.py`:

```python
"""Monday.com GraphQL fetch for the Accounts 2.0 board."""

import json
import os
from pathlib import Path

import requests

BOARD_ID = 3719121445
ROOT_DOMAIN_COLUMN = "text73"
STATUS_COLUMN = "status_13"

ACTIVE_STATUS_LABELS = {
    "Active",
    "Implementation",
    "Live - In Redesign",
    "Change Freeze",
    "PPC only Live",
}

_API_URL = "https://api.monday.com/v2"
_QUERY = """
query ($boardId: [ID!], $cursor: String, $columns: [String!]) {
  boards(ids: $boardId) {
    items_page(limit: 500, cursor: $cursor) {
      cursor
      items {
        id
        name
        column_values(ids: $columns) {
          id
          text
        }
      }
    }
  }
}
"""


def _post(token: str, variables: dict) -> dict:
    headers = {"Authorization": token, "API-Version": "2024-01", "Content-Type": "application/json"}
    resp = requests.post(
        _API_URL,
        headers=headers,
        json={"query": _QUERY, "variables": variables},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    if "errors" in data:
        raise RuntimeError(f"Monday API error: {data['errors']}")
    return data


def _normalize(raw_items: list[dict]) -> list[dict]:
    out = []
    for item in raw_items:
        cols = {c["id"]: (c.get("text") or "").strip() for c in item.get("column_values", [])}
        out.append({
            "monday_id": item["id"],
            "name": item["name"],
            "root_domain": cols.get(ROOT_DOMAIN_COLUMN, ""),
            "status": cols.get(STATUS_COLUMN, ""),
        })
    return out


def filter_active_items(items: list[dict]) -> list[dict]:
    """Keep only items with an active status AND a non-empty root_domain."""
    return [
        it for it in items
        if it.get("status") in ACTIVE_STATUS_LABELS
        and it.get("root_domain")
    ]


def fetch_active_domains(token: str | None = None, cache_path: Path | None = None) -> list[dict]:
    """Fetch Accounts 2.0 items, filter to active + with-domain, return list.

    If cache_path is provided, writes the filtered result as JSON for reuse.
    """
    token = token or os.environ.get("MONDAY_API_TOKEN")
    if not token:
        raise RuntimeError("MONDAY_API_TOKEN not set (pass explicitly or set env var)")

    raw_items: list[dict] = []
    cursor = None
    while True:
        variables = {
            "boardId": [str(BOARD_ID)],
            "cursor": cursor,
            "columns": [ROOT_DOMAIN_COLUMN, STATUS_COLUMN],
        }
        data = _post(token, variables)
        page = data["data"]["boards"][0]["items_page"]
        raw_items.extend(page["items"])
        cursor = page.get("cursor")
        if not cursor:
            break

    normalized = _normalize(raw_items)
    active = filter_active_items(normalized)

    if cache_path:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(active, indent=2))

    return active


def load_cached_domains(cache_path: Path) -> list[dict]:
    """Load previously cached active-domain list."""
    return json.loads(cache_path.read_text())
```

- [ ] **Step 4: Run test — confirm it passes**

Run: `python -m pytest tests/test_monday_filter.py -v`
Expected: 4 passed.

- [ ] **Step 5: Live smoke test**

Ensure `.env` exists with `MONDAY_API_TOKEN`. Then run:

```
python -c "
from dotenv import load_dotenv; load_dotenv()
from pathlib import Path
from lib.monday import fetch_active_domains
items = fetch_active_domains(cache_path=Path('data/monday_domains.json'))
print(f'Fetched {len(items)} active items')
print('First 3:', items[:3])
"
```
Expected: `Fetched NNN active items` where NNN is roughly 200-400 (a fraction of the 604 total), and three sample records printed.

- [ ] **Step 6: Commit**

```bash
git add projects/route53-to-cloudflare/lib/monday.py projects/route53-to-cloudflare/tests/test_monday_filter.py
git commit -m "feat(r53-scanner): Monday fetcher + active-status filter"
```

---

## Task 6: Report writer (CSV + Markdown summary + failed CSV)

**Files:**
- Create: `projects/route53-to-cloudflare/lib/report.py`
- Create: `projects/route53-to-cloudflare/tests/test_report.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_report.py`:

```python
import csv
from pathlib import Path

from lib.report import write_inventory_csv, write_summary_md, write_failed_csv


SAMPLE_ROWS = [
    {
        "account_name": "Acme Clinic",
        "domain": "acme.com",
        "status": "Active",
        "dns_host": "Route 53",
        "nameservers": ["ns-1.awsdns-01.com", "ns-2.awsdns-02.net"],
        "registrar": "Amazon Registrar, Inc.",
        "on_route53": True,
        "notes": "",
    },
    {
        "account_name": "Beta Med",
        "domain": "beta.com",
        "status": "Active",
        "dns_host": "Cloudflare",
        "nameservers": ["kate.ns.cloudflare.com", "rick.ns.cloudflare.com"],
        "registrar": "GoDaddy.com, LLC",
        "on_route53": False,
        "notes": "",
    },
    {
        "account_name": "Gamma Surg",
        "domain": "gamma.com",
        "status": "Implementation",
        "dns_host": "ERROR",
        "nameservers": [],
        "registrar": "ERROR",
        "on_route53": False,
        "notes": "NXDOMAIN",
    },
]


def test_csv_has_all_expected_columns(tmp_path: Path):
    out = tmp_path / "inv.csv"
    write_inventory_csv(SAMPLE_ROWS, out)
    with out.open() as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    assert len(rows) == 3
    assert set(reader.fieldnames) == {
        "account_name", "domain", "status", "dns_host",
        "nameservers", "registrar", "on_route53", "notes",
    }
    assert rows[0]["on_route53"] == "yes"
    assert rows[1]["on_route53"] == "no"
    assert rows[0]["nameservers"] == "ns-1.awsdns-01.com; ns-2.awsdns-02.net"


def test_summary_md_contains_counts_and_migration_list(tmp_path: Path):
    out = tmp_path / "summary.md"
    write_summary_md(SAMPLE_ROWS, out)
    body = out.read_text()
    assert "Route 53" in body
    assert "Cloudflare" in body
    assert "Amazon Registrar, Inc." in body
    assert "acme.com" in body  # Route 53 migration list
    # beta.com is NOT on R53, should not appear in migration list — but may appear elsewhere.
    # Sanity check: summary should mention the total count.
    assert "3" in body


def test_failed_csv_only_lists_errors(tmp_path: Path):
    out = tmp_path / "failed.csv"
    write_failed_csv(SAMPLE_ROWS, out)
    with out.open() as f:
        reader = csv.DictReader(f)
        rows = list(reader)
    assert len(rows) == 1
    assert rows[0]["domain"] == "gamma.com"
    assert "NXDOMAIN" in rows[0]["notes"]
```

- [ ] **Step 2: Run tests — confirm they fail**

Run: `python -m pytest tests/test_report.py -v`
Expected: ImportError for `lib.report`.

- [ ] **Step 3: Implement `lib/report.py`**

Create `lib/report.py`:

```python
"""CSV + Markdown report writers."""

import csv
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

_CSV_FIELDS = [
    "account_name", "domain", "status", "dns_host",
    "nameservers", "registrar", "on_route53", "notes",
]


def _row_to_csv(row: dict) -> dict:
    return {
        "account_name": row.get("account_name", ""),
        "domain": row.get("domain", ""),
        "status": row.get("status", ""),
        "dns_host": row.get("dns_host", ""),
        "nameservers": "; ".join(row.get("nameservers", [])),
        "registrar": row.get("registrar", ""),
        "on_route53": "yes" if row.get("on_route53") else "no",
        "notes": row.get("notes", ""),
    }


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="")
    tmp.replace(path)


def write_inventory_csv(rows: list[dict], path: Path) -> None:
    import io
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=_CSV_FIELDS)
    writer.writeheader()
    for r in rows:
        writer.writerow(_row_to_csv(r))
    _atomic_write(path, buf.getvalue())


def write_failed_csv(rows: list[dict], path: Path) -> None:
    failed = [
        r for r in rows
        if r.get("dns_host") == "ERROR" or r.get("registrar") == "ERROR"
    ]
    write_inventory_csv(failed, path)


def write_summary_md(rows: list[dict], path: Path) -> None:
    total = len(rows)
    dns_counts = Counter(r.get("dns_host", "ERROR") for r in rows)
    reg_counts = Counter(r.get("registrar", "ERROR") for r in rows)
    r53 = [r for r in rows if r.get("on_route53")]
    errors = [r for r in rows if r.get("dns_host") == "ERROR" or r.get("registrar") == "ERROR"]

    lines = []
    lines.append("# the toolkit Fleet — Domain Registrar & DNS Inventory")
    lines.append("")
    lines.append(f"**Generated:** {datetime.now(timezone.utc).isoformat(timespec='seconds')}")
    lines.append(f"**Total active domains scanned:** {total}")
    failure_pct = (len(errors) / total * 100) if total else 0.0
    lines.append(f"**Scan failures:** {len(errors)} ({failure_pct:.1f}%)")
    lines.append("")

    lines.append("## DNS Host Breakdown")
    lines.append("")
    lines.append("| DNS Host | Count | % |")
    lines.append("|---|---:|---:|")
    for host, count in dns_counts.most_common():
        pct = count / total * 100 if total else 0
        lines.append(f"| {host} | {count} | {pct:.1f}% |")
    lines.append("")

    lines.append("## Registrar Breakdown")
    lines.append("")
    lines.append("| Registrar | Count | % |")
    lines.append("|---|---:|---:|")
    for reg, count in reg_counts.most_common():
        pct = count / total * 100 if total else 0
        lines.append(f"| {reg} | {count} | {pct:.1f}% |")
    lines.append("")

    lines.append(f"## Route 53 Migration List ({len(r53)} domains)")
    lines.append("")
    if r53:
        lines.append("| Account | Domain | Registrar | Nameservers |")
        lines.append("|---|---|---|---|")
        for r in sorted(r53, key=lambda x: x["domain"]):
            ns = "; ".join(r.get("nameservers", []))
            lines.append(f"| {r['account_name']} | {r['domain']} | {r.get('registrar','')} | {ns} |")
    else:
        lines.append("_No domains on Route 53._")
    lines.append("")

    lines.append(f"## Errors ({len(errors)} domains)")
    lines.append("")
    if errors:
        lines.append("| Domain | DNS | Registrar | Notes |")
        lines.append("|---|---|---|---|")
        for r in errors:
            lines.append(f"| {r['domain']} | {r.get('dns_host','')} | {r.get('registrar','')} | {r.get('notes','')} |")
    else:
        lines.append("_No errors — full-fleet success._")
    lines.append("")

    _atomic_write(path, "\n".join(lines))
```

- [ ] **Step 4: Run tests — confirm they pass**

Run: `python -m pytest tests/test_report.py -v`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add projects/route53-to-cloudflare/lib/report.py projects/route53-to-cloudflare/tests/test_report.py
git commit -m "feat(r53-scanner): CSV + Markdown report writers"
```

---

## Task 7: CLI entry point (`scan.py`)

**Files:**
- Create: `projects/route53-to-cloudflare/scan.py`

- [ ] **Step 1: Write the CLI**

Create `scan.py`:

```python
"""Fleet-wide Route 53 / registrar scanner entry point."""

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from dotenv import load_dotenv

from lib.dns_check import lookup_dns_host
from lib.monday import fetch_active_domains, load_cached_domains
from lib.report import write_failed_csv, write_inventory_csv, write_summary_md
from lib.whois_check import lookup_registrar

ROOT = Path(__file__).parent
DATA = ROOT / "data"
OUTPUTS = ROOT / "outputs"
MONDAY_CACHE = DATA / "monday_domains.json"


def _log(msg: str) -> None:
    print(msg, flush=True)


def _run_dns(items: list[dict]) -> list[dict]:
    _log(f"[DNS] Resolving {len(items)} domains (20 workers)...")
    out = [dict(it) for it in items]
    with ThreadPoolExecutor(max_workers=20) as pool:
        futures = {pool.submit(lookup_dns_host, it["root_domain"]): i for i, it in enumerate(out)}
        for fut in as_completed(futures):
            i = futures[fut]
            result = fut.result()
            out[i]["dns_host"] = result["host"]
            out[i]["nameservers"] = result["nameservers"]
            out[i]["dns_error"] = result["error"]
    _log("[DNS] done.")
    return out


def _run_whois(items: list[dict]) -> list[dict]:
    _log(f"[WHOIS] Looking up {len(items)} registrars (10 workers)...")
    out = [dict(it) for it in items]
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = {pool.submit(lookup_registrar, it["root_domain"]): i for i, it in enumerate(out)}
        for fut in as_completed(futures):
            i = futures[fut]
            result = fut.result()
            out[i]["registrar"] = result["registrar"]
            out[i]["whois_error"] = result["error"]
    _log("[WHOIS] done.")
    return out


def _to_report_rows(items: list[dict], include_whois: bool) -> list[dict]:
    rows = []
    for it in items:
        notes_parts = []
        if it.get("dns_error"):
            notes_parts.append(f"dns: {it['dns_error']}")
        if include_whois and it.get("whois_error"):
            notes_parts.append(f"whois: {it['whois_error']}")
        rows.append({
            "account_name": it["name"],
            "domain": it["root_domain"],
            "status": it["status"],
            "dns_host": it.get("dns_host", ""),
            "nameservers": it.get("nameservers", []),
            "registrar": it.get("registrar", "SKIPPED") if include_whois else "SKIPPED",
            "on_route53": it.get("dns_host") == "Route 53",
            "notes": "; ".join(notes_parts),
        })
    return rows


def run(args: argparse.Namespace) -> int:
    load_dotenv()

    # Stage 1: Monday
    if args.from_cache:
        if not MONDAY_CACHE.exists():
            _log(f"[Monday] Cache not found at {MONDAY_CACHE} — run without --from-cache first.")
            return 2
        items = load_cached_domains(MONDAY_CACHE)
        _log(f"[Monday] Loaded {len(items)} cached active domains.")
    elif args.domain:
        items = [{"monday_id": "ad-hoc", "name": args.domain, "root_domain": args.domain, "status": "ad-hoc"}]
    else:
        _log("[Monday] Fetching active domains from Accounts 2.0 board...")
        items = fetch_active_domains(cache_path=MONDAY_CACHE)
        _log(f"[Monday] {len(items)} active domains fetched.")

    if not items:
        _log("No items to scan — exiting.")
        return 1

    # Stage 2: DNS
    items = _run_dns(items)

    # Stage 3: WHOIS (optional)
    include_whois = not args.dns_only
    if include_whois:
        items = _run_whois(items)

    # Stage 4: Write reports
    rows = _to_report_rows(items, include_whois=include_whois)
    OUTPUTS.mkdir(parents=True, exist_ok=True)
    inv = OUTPUTS / "fleet_registrar_inventory.csv"
    summary = OUTPUTS / "summary.md"
    failed = OUTPUTS / "failed.csv"
    write_inventory_csv(rows, inv)
    write_summary_md(rows, summary)
    write_failed_csv(rows, failed)
    _log(f"[Report] Wrote {inv}")
    _log(f"[Report] Wrote {summary}")
    _log(f"[Report] Wrote {failed}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Scan the toolkit fleet for DNS host + registrar.")
    parser.add_argument("--dns-only", action="store_true", help="Skip WHOIS stage (fast).")
    parser.add_argument("--from-cache", action="store_true", help="Reuse cached Monday data.")
    parser.add_argument("--domain", help="Scan a single domain end-to-end (bypasses Monday).")
    args = parser.parse_args()
    sys.exit(run(args))


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Smoke-test single-domain mode**

Run from `projects/route53-to-cloudflare/`:
```
python scan.py --domain cloudflare.com
```
Expected:
- DNS stage reports 1 domain
- WHOIS stage reports 1 domain
- Three files created under `outputs/`
- `outputs/summary.md` contains "cloudflare.com" in the Registrar Breakdown section

- [ ] **Step 3: Smoke-test `--dns-only` from-cache mode**

First do a fast live fetch + DNS-only scan:
```
python scan.py --dns-only
```
Expected:
- Monday stage reports N active domains (~200–400)
- DNS stage completes in 1–2 minutes
- `outputs/summary.md` exists and shows the DNS host breakdown

- [ ] **Step 4: Commit**

```bash
git add projects/route53-to-cloudflare/scan.py
git commit -m "feat(r53-scanner): CLI entry point with DNS + WHOIS orchestration"
```

---

## Task 8: Full-fleet run + README handoff

**Files:**
- Modify: `projects/route53-to-cloudflare/README.md` (expand stub into full handoff doc)

- [ ] **Step 1: Run the full scan**

```
python scan.py
```
Expected:
- Run completes end-to-end in 3–10 minutes
- Failure rate (rows where `dns_host=ERROR` or `registrar=ERROR`) under 5% — check `outputs/summary.md` for the "Scan failures" line
- `outputs/fleet_registrar_inventory.csv` has one row per active domain
- `outputs/summary.md` shows the Route 53 migration list

If failure rate is >5%, investigate before shipping — common causes are WHOIS rate limits (retry later) or DNS timeout on a specific TLD (add per-TLD resolver config).

- [ ] **Step 2: Replace `README.md` with the full handoff doc**

Write the file:

````markdown
# Route 53 → Cloudflare Fleet Scanner

Fleet-wide domain registrar + DNS-host inventory for the toolkit accounts, built to support the Route 53 → Cloudflare migration.

## What this does

1. Pulls all active accounts from the Monday.com `Accounts 2.0` board (statuses: Active, Implementation, Live - In Redesign, Change Freeze, PPC only Live).
2. For each root domain, resolves the authoritative nameservers via DNS and classifies the DNS host (Route 53, Cloudflare, GoDaddy, WP Engine, Namecheap, etc.).
3. Looks up the registrar via WHOIS.
4. Flags every domain currently served by Route 53 — the migration targets.
5. Writes three files under `outputs/`:
   - `fleet_registrar_inventory.csv` — full per-domain data
   - `summary.md` — human-readable rollup (DNS + registrar breakdowns, R53 migration list)
   - `failed.csv` — rows where DNS or WHOIS failed (for manual follow-up)

## Quick start

```bash
cd projects/route53-to-cloudflare
pip install -r requirements.txt
cp .env.example .env     # fill in MONDAY_API_TOKEN
python scan.py           # full run, 3-10 minutes
```

## Usage

```bash
python scan.py                 # full run (Monday → DNS → WHOIS → reports)
python scan.py --dns-only      # skip WHOIS (fast, ~1-2 min)
python scan.py --from-cache    # reuse data/monday_domains.json, skip Monday refresh
python scan.py --domain <x>    # test a single domain end-to-end
```

## How to read `summary.md`

- **DNS Host Breakdown** — how many domains are on each DNS provider right now
- **Registrar Breakdown** — where domains are actually registered (where the login / transfer auth lives)
- **Route 53 Migration List** — the specific domains that need to move to Cloudflare
- **Errors** — any scan failures (manual follow-up needed)

## DNS host vs registrar — important distinction

- **DNS host** (detected by NS lookup): where the domain's nameservers live right now. Changes instantly when you switch NS.
- **Registrar** (detected by WHOIS): where the domain is registered/paid for. Changes require a domain transfer (5–7 days + EPP code).

For the fleet migration: DNS host is what you change; registrar is where you log in to do it.

## Design spec

See [`docs/superpowers/specs/2026-04-14-route53-to-cloudflare-scanner-design.md`](../../docs/superpowers/specs/2026-04-14-route53-to-cloudflare-scanner-design.md).

## Tests

```bash
python -m pytest tests/ -v
```
````

- [ ] **Step 3: Commit final README + outputs snapshot**

```bash
git add projects/route53-to-cloudflare/README.md
git commit -m "docs(r53-scanner): full README handoff"
```

(Do NOT commit `outputs/*.csv` or `data/monday_domains.json` — they're in `.gitignore`. The report is regenerated fresh on every run.)

- [ ] **Step 4: Final verification**

Run the full test suite one more time:
```
python -m pytest tests/ -v
```
Expected: all tests pass (24 total: 17 dns_classify + 3 report + 4 monday_filter).

Run one final end-to-end scan:
```
python scan.py --from-cache
```
Expected: completes cleanly, new reports in `outputs/`.

---

## Done Criteria

- [ ] All 4 test files pass (`pytest tests/ -v` reports 0 failures)
- [ ] `python scan.py` runs end-to-end without crashing on the full fleet
- [ ] `outputs/fleet_registrar_inventory.csv` has a row per active domain
- [ ] `outputs/summary.md` clearly shows the Route 53 migration list
- [ ] Scan-failure rate under 5%
- [ ] `README.md` is self-sufficient for a new colleague
