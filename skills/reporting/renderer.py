"""Fleet Ops reporting template renderer using Jinja2."""

from __future__ import annotations

import os
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

_TEMPLATES_DIR = Path(__file__).parent / "templates"


class ReportRenderer:
    """Render company-branded HTML (and optionally PDF) reports from Jinja2 templates."""

    def __init__(self, templates_dir: str | Path = _TEMPLATES_DIR) -> None:
        self.env = Environment(
            loader=FileSystemLoader(str(templates_dir)),
            autoescape=select_autoescape(["html"]),
        )

    def render_html(self, template_name: str, data: dict) -> str:
        """Render a Jinja2 template with the given data dict and return HTML string."""
        template = self.env.get_template(template_name)
        return template.render(**data)

    def render_pdf(self, html: str) -> bytes | None:
        """Convert HTML to PDF bytes using weasyprint. Returns None if unavailable."""
        try:
            from weasyprint import HTML  # type: ignore

            return HTML(string=html).write_pdf()
        except Exception:
            # WeasyPrint may be installed but its native C libraries (libgobject, etc.)
            # may be absent (common on Windows). Treat as graceful no-op.
            return None

    def save(
        self,
        html: str,
        output_dir: str | Path,
        filename: str,
        pdf: bool = True,
    ) -> dict[str, Path]:
        """Save rendered HTML (and optionally PDF) to output_dir.

        Returns a dict with 'html' key (and 'pdf' if generated).
        """
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        saved: dict[str, Path] = {}

        html_path = output_dir / filename
        html_path.write_text(html, encoding="utf-8")
        saved["html"] = html_path

        if pdf:
            pdf_bytes = self.render_pdf(html)
            if pdf_bytes is not None:
                pdf_filename = Path(filename).stem + ".pdf"
                pdf_path = output_dir / pdf_filename
                pdf_path.write_bytes(pdf_bytes)
                saved["pdf"] = pdf_path

        return saved
