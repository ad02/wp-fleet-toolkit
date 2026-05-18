"""Tests for reading the active-divi-sites CSV."""
from pathlib import Path

import pytest

from core.divi_gform.sites import read_active_divi_sites
from core.divi_gform.models import Site


def test_reads_domain_and_divi_filter(tmp_path: Path):
    csv_path = tmp_path / "sites.csv"
    csv_path.write_text(
        "Domain,Monday Status,Divi\n"
        "example.com,Active,Yes\n"
        "other.com,Active,No\n"
        "third.com,Active,Yes\n"
    )
    sites = read_active_divi_sites(csv_path)
    assert [s.domain for s in sites] == ["example.com", "third.com"]


def test_skips_rows_missing_domain(tmp_path: Path):
    csv_path = tmp_path / "sites.csv"
    csv_path.write_text(
        "Domain,Divi\n"
        ",Yes\n"
        "example.com,Yes\n"
    )
    sites = read_active_divi_sites(csv_path)
    assert [s.domain for s in sites] == ["example.com"]


def test_treats_missing_divi_column_as_include(tmp_path: Path):
    """If the CSV has no Divi column, include all rows — caller is responsible for filter."""
    csv_path = tmp_path / "sites.csv"
    csv_path.write_text(
        "Domain\n"
        "example.com\n"
        "other.com\n"
    )
    sites = read_active_divi_sites(csv_path)
    assert len(sites) == 2


def test_normalizes_domain(tmp_path: Path):
    csv_path = tmp_path / "sites.csv"
    csv_path.write_text(
        "Domain,Divi\n"
        "  HTTPS://Example.com/  ,Yes\n"
    )
    sites = read_active_divi_sites(csv_path)
    assert sites[0].domain == "example.com"


def test_reads_real_csv_schema(tmp_path: Path):
    """Exercise the actual 8-column header format from data/reports/active-divi-sites-*.csv."""
    csv_path = tmp_path / "sites.csv"
    csv_path.write_text(
        "Domain,Monday Status,Found In,MainWP Status,Active Theme,Divi,WPE Install,Notes\n"
        "advancedimagemedspa.com,Active,MainWP,connected,MainWP 1.0,Yes,advimg,\n"
        "nondivi.com,Active,MainWP,connected,Astra,No,nondivi,\n"
        "withcomma.com,Active,MainWP,connected,MainWP 1.0,Yes,withcomma,\"note, with comma\"\n"
    )
    sites = read_active_divi_sites(csv_path)
    domains = [s.domain for s in sites]
    assert "advancedimagemedspa.com" in domains
    assert "withcomma.com" in domains
    assert "nondivi.com" not in domains  # excluded by Divi=No
