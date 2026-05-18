# Reporting Skills

company-branded HTML + PDF report generation with Jinja2 templates.

## Shared Infrastructure
- `renderer.py` — Jinja2 template engine + weasyprint PDF export
- `templates/base.html` — company branding (Deep Teal, Gold accents, Montserrat/Open Sans)
- `templates/components/` — Reusable macros (KPI cards, tables, badges, action items)

## Skills

| Skill | Description | Inputs |
|-------|-------------|--------|
| `reporting.monthly_report` | Monthly ops summary (health, compliance, issues) | target, optional: month, data |
| `reporting.performance_report` | Before/after metrics comparison | target, optional: data, period |
| `reporting.audit_report` | Infrastructure audit results | target, optional: data |
| `reporting.executive_summary` | 1-page client summary with KPIs and action items | target, optional: data |
| `reporting.infrastructure_performance` | Fleet-wide WPE + CF report with trending | target, optional: data |

## Snapshot System
- `snapshot.py` — Save/load/compare dated JSON snapshots
- Snapshots stored in `data/snapshots/YYYY-MM-DD.json`
- Enables month-over-month comparison when multiple snapshots exist

## Output
- HTML reports saved to `data/reports/`
- PDF generation available if weasyprint installed
- All reports use ACME Co branding

## Usage
```bash
fleet run reporting.monthly_report --target account-1
fleet run reporting.audit_report --target drjones.com
fleet run reporting.executive_summary --target account-3
```
