# Phase 7: Reporting Skills — Design Spec

> **Date:** 2026-03-31
> **Status:** Approved
> **Purpose:** Build 4 reporting skills + Jinja2 template engine with company branding, HTML + PDF output.

---

## 1. Overview

Reporting skills aggregate data from existing infrastructure skills (CF, WPE, Monday) and render company-branded HTML reports. PDF via weasyprint. Templates use Jinja2 with reusable components (KPI cards, tables, badges, progress bars).

**Branding:** ACME Co brand-kit.json — Deep Teal (#174B6A), Sky Blue (#2EA3F2), Muted Gold (#C6A862), Montserrat headings, Open Sans body.

---

## 2. File Structure

```
skills/reporting/
├── __init__.py
├── SKILL.md
├── renderer.py              # Jinja2 + weasyprint engine
├── monthly_report.py        # Monthly ops summary per account
├── performance_report.py    # Before/after comparison
├── audit_report.py          # Infrastructure audit results
├── executive_summary.py     # 1-page client summary
└── templates/
    ├── base.html            # company-branded base template
    ├── monthly.html         # Monthly report template
    ├── performance.html     # Performance comparison template
    ├── audit.html           # Audit report template
    ├── executive.html       # Executive summary template
    └── components/
        ├── kpi_card.html
        ├── table.html
        ├── badge.html
        └── action_item.html
```

## 3. Skills

| Skill | Inputs | What it generates | Data from |
|-------|--------|------------------|-----------|
| `reporting.monthly_report` | target (account/all), month | Full monthly summary | WPE install_info, CF audit_config, WPE cpu_monitor, WPE plugin_audit, Monday site_status |
| `reporting.performance_report` | target (domain), period | Before/after metrics | CF bot_analysis, WPE site_health |
| `reporting.audit_report` | target (domain/account/all) | Infrastructure audit | CF o2o_verify, CF dns_check, CF check_waf, WPE plugin_audit |
| `reporting.executive_summary` | target (account), data (dict) | 1-page client summary | Aggregated from any report data passed in |

Each skill:
1. Runs the source skills to gather data (or accepts pre-gathered data)
2. Passes data to Jinja2 template
3. Renders HTML
4. Optionally renders PDF via weasyprint
5. Saves to `data/reports/{filename}.html` (and `.pdf`)
6. Returns SkillResult with file path + summary

## 4. Renderer (skills/reporting/renderer.py)

```python
class ReportRenderer:
    def render_html(template_name, data) -> str  # returns HTML string
    def render_pdf(html) -> bytes                 # returns PDF bytes
    def save(html, pdf, output_dir, filename)     # saves files
```

- Jinja2 environment points to `skills/reporting/templates/`
- Templates extend `base.html` which has full the toolkit CSS inline
- weasyprint for PDF (optional — graceful if not installed)

## 5. QA Strategy

| Risk | Test |
|------|------|
| Template render error (missing variable) | Test each template with minimal data |
| WeasyPrint not installed | Graceful skip, HTML-only output |
| Empty data (zero sites, zero issues) | Templates handle zero-state |
| Large report (all 509 installs) | Verify renders under 5s |
| CSS print styling | Verify print media queries exist |
| Jinja2 XSS (user data in templates) | Use `|e` escaping |

**~20 new tests**

## 6. Dependencies

```
jinja2>=3.1
weasyprint>=62.0  # optional, for PDF
```

## 7. Build Order

1. Add jinja2 + weasyprint to pyproject.toml
2. Create base.html template (company branding CSS)
3. Create component templates
4. Create renderer.py + tests
5. Create 4 report templates
6. Create 4 reporting skills + tests
7. SKILL.md + verification
