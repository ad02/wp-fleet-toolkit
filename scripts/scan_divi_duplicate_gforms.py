#!/usr/bin/env python3
"""Scan active Divi sites for pages with duplicate Gravity Forms.

Usage:
    python scripts/scan_divi_duplicate_gforms.py \\
        --input data/reports/active-divi-sites-2026-04-09.csv \\
        --output data/reports/divi-duplicate-gforms-2026-04-13.csv

    # Quick dry-run against one or more specific domains:
    python scripts/scan_divi_duplicate_gforms.py --sites example.com,other.com
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.divi_gform.fetcher import Fetcher
from core.divi_gform.models import Site, SiteResult
from core.divi_gform.report import write_report
from core.divi_gform.scanner import scan_site
from core.divi_gform.sites import read_active_divi_sites

SITE_CONCURRENCY = 10


def _default_input() -> Path:
    reports = Path("data/reports")
    candidates = sorted(reports.glob("active-divi-sites-*.csv"), reverse=True)
    if not candidates:
        sys.exit("No active-divi-sites-*.csv found. Use --input to specify one.")
    return candidates[0]


def _default_output() -> Path:
    return Path(f"data/reports/divi-duplicate-gforms-{date.today().isoformat()}.csv")


def _parse_sites(raw: str) -> list[Site]:
    return [Site(domain=d.strip().lower()) for d in raw.split(",") if d.strip()]


def _print_summary(results: list[SiteResult], output: Path, *, partial: bool = False) -> None:
    from collections import Counter
    counts = Counter(r.status for r in results)
    status_order = ("affected", "clean", "not_divi", "no_sitemap", "fetch_failed")
    breakdown = ", ".join(f"{s}={counts.get(s, 0)}" for s in status_order)
    prefix = "Interrupted — partial results" if partial else f"Scanned {len(results)} sites"
    print(f"{prefix} ({breakdown}). Report: {output}")


async def _run(sites: list[Site], output: Path, verbose: bool) -> None:
    sem = asyncio.Semaphore(SITE_CONCURRENCY)
    results: list[SiteResult] = []
    interrupted = False

    async with Fetcher() as fetcher:
        async def _bounded(site: Site) -> SiteResult:
            async with sem:
                try:
                    r = await scan_site(site, fetcher)
                except Exception as e:  # defensive — never let one site kill the run
                    r = SiteResult(
                        domain=site.domain,
                        status="fetch_failed",
                        notes=f"{type(e).__name__}: {e}",
                    )
                if verbose:
                    print(
                        f"[{r.status:>14}] {site.domain} "
                        f"({len(r.findings)} finding(s))",
                        file=sys.stderr,
                        flush=True,
                    )
                return r

        tasks = [asyncio.create_task(_bounded(s)) for s in sites]
        try:
            for coro in asyncio.as_completed(tasks):
                results.append(await coro)
        except (KeyboardInterrupt, asyncio.CancelledError):
            interrupted = True
            for t in tasks:
                t.cancel()
            # swallow CancelledError from the pending tasks
            await asyncio.gather(*tasks, return_exceptions=True)

    results.sort(key=lambda r: r.domain)
    write_report(results, output)
    _print_summary(results, output, partial=interrupted)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="CSV of active Divi sites (default: latest data/reports/active-divi-sites-*.csv).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="CSV report output path (default: data/reports/divi-duplicate-gforms-<today>.csv).",
    )
    parser.add_argument(
        "--sites",
        type=str,
        default="",
        help="Comma-separated domain list (bypasses --input). For dry-runs.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Log per-site outcome to stderr as the scan progresses.",
    )
    args = parser.parse_args()

    if args.sites:
        sites = _parse_sites(args.sites)
    else:
        input_path = args.input or _default_input()
        sites = read_active_divi_sites(input_path)

    if not sites:
        sys.exit("No sites to scan.")

    output = args.output or _default_output()
    asyncio.run(_run(sites, output, args.verbose))


if __name__ == "__main__":
    main()
