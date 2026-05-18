"""Tests for CSV report writing."""
import csv
from pathlib import Path

from core.divi_gform.models import PageFinding, SiteResult
from core.divi_gform.report import write_report


def test_writes_header_and_all_sites(tmp_path: Path):
    out = tmp_path / "report.csv"
    results = [
        SiteResult(domain="clean.com", status="clean"),
        SiteResult(domain="skip.com", status="not_divi"),
        SiteResult(
            domain="bad.com",
            status="affected",
            findings=[
                PageFinding(
                    url="https://bad.com/contact/",
                    form_id="gform_5",
                    occurrences=2,
                    desktop_container=".et_pb_section.et-hide-on-mobile",
                    mobile_container=".et_pb_section.et-hide-on-desktop",
                )
            ],
        ),
    ]
    write_report(results, out)

    with out.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    assert rows[0]["domain"] == "clean.com"
    assert rows[0]["scan_status"] == "clean"
    assert rows[0]["form_id"] == ""
    assert rows[1]["domain"] == "skip.com"
    assert rows[1]["scan_status"] == "not_divi"
    assert rows[2]["domain"] == "bad.com"
    assert rows[2]["scan_status"] == "affected"
    assert rows[2]["form_id"] == "gform_5"
    assert rows[2]["occurrences"] == "2"
    assert ".et-hide-on-desktop" in rows[2]["mobile_container"]


def test_affected_site_with_multiple_pages_writes_multiple_rows(tmp_path: Path):
    out = tmp_path / "report.csv"
    results = [
        SiteResult(
            domain="multi.com",
            status="affected",
            findings=[
                PageFinding(url="https://multi.com/", form_id="gform_1",
                            occurrences=2, desktop_container="a", mobile_container="b"),
                PageFinding(url="https://multi.com/contact/", form_id="gform_1",
                            occurrences=2, desktop_container="a", mobile_container="b"),
            ],
        ),
    ]
    write_report(results, out)
    with out.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 2
    assert rows[0]["url"].endswith("/")
    assert rows[1]["url"].endswith("/contact/")


def test_writes_expected_header(tmp_path: Path):
    out = tmp_path / "report.csv"
    write_report([SiteResult(domain="x.com", status="clean")], out)
    header = out.read_text(encoding="utf-8").splitlines()[0]
    assert header == (
        "domain,url,form_id,occurrences,desktop_container,"
        "mobile_container,scan_status,notes"
    )
