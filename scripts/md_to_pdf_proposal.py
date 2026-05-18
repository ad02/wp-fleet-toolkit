"""Convert the WPE decommission proposal markdown to a polished PDF via Playwright."""
from __future__ import annotations

import sys
from pathlib import Path

import markdown
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = "data/reports/wpe-decommission-2026-04-27"
TARGETS = [
    (f"{REPORT_DIR}/wpe-decommission-proposal-2026-04-27.md",
     f"{REPORT_DIR}/wpe-decommission-proposal-2026-04-27.pdf"),
    (f"{REPORT_DIR}/wpe-consolidation-summary-2026-04-27.md",
     f"{REPORT_DIR}/wpe-consolidation-summary-2026-04-27.pdf"),
    (f"{REPORT_DIR}/wpe-consolidation-simulation-2026-04-27.md",
     f"{REPORT_DIR}/wpe-consolidation-simulation-2026-04-27.pdf"),
]

CSS_STYLES = """
@page { size: Letter; margin: 0.75in 0.85in 0.85in 0.85in; }
body { font-family: 'Segoe UI', 'Helvetica Neue', Arial, sans-serif; font-size: 10.5pt; line-height: 1.55; color: #222; max-width: 100%; margin: 0; }
h1 { color: #0a3d62; font-size: 22pt; margin-bottom: 0.1em; border-bottom: 3px solid #0a3d62; padding-bottom: 0.3em; }
h2 { color: #0a3d62; font-size: 14pt; margin-top: 1.4em; margin-bottom: 0.4em; border-bottom: 1px solid #d0d7de; padding-bottom: 0.2em; page-break-after: avoid; }
h3 { color: #1e6091; font-size: 11.5pt; margin-top: 1em; page-break-after: avoid; }
hr { border: none; border-top: 1px solid #e1e4e8; margin: 1.2em 0; }
table { border-collapse: collapse; width: 100%; margin: 0.6em 0 1em; font-size: 9.5pt; page-break-inside: avoid; }
th { background: #f1f4f8; color: #0a3d62; text-align: left; padding: 6px 9px; border-bottom: 2px solid #c7d0db; }
td { padding: 5px 9px; border-bottom: 1px solid #eef1f5; vertical-align: top; }
ol, ul { padding-left: 1.4em; }
li { margin: 0.18em 0; }
code { background: #f1f4f8; padding: 1px 5px; border-radius: 3px; font-size: 9.5pt; color: #0a3d62; font-family: 'Consolas', 'Courier New', monospace; }
strong { color: #0a3d62; }
blockquote { border-left: 3px solid #0a3d62; margin: 1em 0; padding: 0.3em 1em; color: #555; background: #f7f9fb; }
"""


def _render(src: Path, out: Path, page) -> None:
    html_body = markdown.markdown(
        src.read_text(encoding="utf-8"),
        extensions=["tables", "fenced_code", "sane_lists"],
    )
    html_doc = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<style>{CSS_STYLES}</style></head><body>{html_body}</body></html>"
    )
    page.set_content(html_doc, wait_until="load")
    page.pdf(
        path=str(out),
        format="Letter",
        margin={"top": "0.75in", "bottom": "0.85in", "left": "0.85in", "right": "0.85in"},
        print_background=True,
        display_header_footer=True,
        footer_template="<div style='font-size:9pt;color:#888;width:100%;text-align:right;padding-right:0.85in;'>Page <span class='pageNumber'></span> / <span class='totalPages'></span></div>",
        header_template="<div></div>",
    )
    print(f"wrote {out}")


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        for src_rel, out_rel in TARGETS:
            src, out = ROOT / src_rel, ROOT / out_rel
            if not src.exists():
                print(f"skip (missing): {src}", file=sys.stderr)
                continue
            _render(src, out, page)
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
