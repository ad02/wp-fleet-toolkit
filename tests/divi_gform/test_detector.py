"""Tests for Divi Gravity Forms HTML detector.

Detector flags pages with the desktop/mobile split-form pattern:
2+ <form id="gform_*"> elements where at least one lives in a
desktop-only Divi section AND another lives in a mobile-only section.
Form IDs may be the same OR different — what matters is the structural
split that emits two <form> tags on every page load.
"""
from pathlib import Path

from core.divi_gform.detector import find_duplicate_gforms, is_divi_site

FIXTURES = Path(__file__).parent.parent / "fixtures" / "divi_gform"


def _load(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class TestIsDiviSite:
    def test_detects_et_pb_section_class(self):
        assert is_divi_site(_load("clean_divi_page.html")) is True

    def test_detects_divi_theme_path(self):
        assert is_divi_site('<html><link href="/wp-content/themes/Divi/style.css"></html>') is True

    def test_detects_divi_child_theme_path(self):
        assert is_divi_site('<html><link href="/wp-content/themes/divi-child/style.css"></html>') is True

    def test_returns_false_for_non_divi(self):
        assert is_divi_site(_load("not_divi.html")) is False

    def test_is_case_insensitive_on_theme_path(self):
        assert is_divi_site('<html><link href="/WP-CONTENT/themes/DIVI/style.css"></html>') is True


class TestFindSplitGforms:
    """Tests for the desktop/mobile split-form detection rule."""

    def test_flags_split_with_same_form_id(self):
        """Same gform_N appears in both desktop and mobile sections."""
        html = _load("duplicate_gform_page.html")  # gform_7 in et-hide-on-mobile + et-hide-on-desktop
        findings = find_duplicate_gforms(html)
        assert len(findings) == 1
        assert findings[0].form_id == "gform_7"
        assert findings[0].occurrences == 2
        assert "et-hide-on-mobile" in findings[0].desktop_container
        assert "et-hide-on-desktop" in findings[0].mobile_container

    def test_flags_split_with_different_form_ids(self):
        """Different gform IDs in the desktop and mobile sections — Kelsey's pattern."""
        html = """
        <html><body>
          <section class="et_pb_section et-hide-on-mobile">
            <form id="gform_3"><input name="email"></form>
          </section>
          <section class="et_pb_section et-hide-on-desktop">
            <form id="gform_5"><input name="email"></form>
          </section>
        </body></html>
        """
        findings = find_duplicate_gforms(html)
        assert len(findings) == 1
        assert findings[0].form_id == "gform_3,gform_5"
        assert "desktop_ids=gform_3" in findings[0].notes
        assert "mobile_ids=gform_5" in findings[0].notes

    def test_flags_split_via_section_id_labels(self):
        """Visibility hint via id='desktop-contact' / id='mobile-contact'."""
        html = """
        <html><body>
          <section class="et_pb_section" id="desktop-contact">
            <form id="gform_1"></form>
          </section>
          <section class="et_pb_section" id="mobile-contact">
            <form id="gform_1"></form>
          </section>
        </body></html>
        """
        findings = find_duplicate_gforms(html)
        assert len(findings) == 1

    def test_flags_split_via_inline_media_query(self):
        """Visibility via @media display:none in <head>."""
        html = """
        <html>
          <head><style>
            @media (max-width: 980px) { .et_pb_section_3 { display: none; } }
            @media (min-width: 981px) { .et_pb_section_4 { display: none; } }
          </style></head>
          <body>
            <section class="et_pb_section et_pb_section_3">
              <form id="gform_1"></form>
            </section>
            <section class="et_pb_section et_pb_section_4">
              <form id="gform_1"></form>
            </section>
          </body>
        </html>
        """
        findings = find_duplicate_gforms(html)
        assert len(findings) == 1

    def test_ignores_two_different_forms_no_visibility_split(self):
        """Two forms but neither is hidden by viewport — not the bug."""
        html = _load("two_different_forms.html")
        findings = find_duplicate_gforms(html)
        assert findings == []

    def test_ignores_single_form(self):
        findings = find_duplicate_gforms(_load("clean_divi_page.html"))
        assert findings == []

    def test_ignores_two_forms_both_desktop_only(self):
        """Both forms hidden on mobile → no split, just a duplicate desktop form."""
        html = """
        <html><body>
          <section class="et_pb_section et-hide-on-mobile">
            <form id="gform_4"></form>
          </section>
          <section class="et_pb_section et-hide-on-mobile">
            <form id="gform_4"></form>
          </section>
        </body></html>
        """
        findings = find_duplicate_gforms(html)
        assert findings == []

    def test_ignores_two_forms_both_mobile_only(self):
        html = """
        <html><body>
          <section class="et_pb_section et-hide-on-desktop">
            <form id="gform_4"></form>
          </section>
          <section class="et_pb_section et-hide-on-desktop">
            <form id="gform_4"></form>
          </section>
        </body></html>
        """
        findings = find_duplicate_gforms(html)
        assert findings == []

    def test_ignores_form_outside_divi_container(self):
        """Form not inside any et_pb_* container can't be classified."""
        html = """
        <html><body>
          <form id="gform_1"></form>
          <form id="gform_2"></form>
        </body></html>
        """
        findings = find_duplicate_gforms(html)
        assert findings == []
