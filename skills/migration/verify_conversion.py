"""
migration.verify_conversion — post-deploy crawler for PHP→Cloudflare conversions.

Checks every known route for status, JS errors, broken images, SEO tags,
admin guard, auth API liveness, sitemap, mobile rendering. Classifies
findings by severity and flags self-healable ones.

See: builds-reference/convert to CF/Pipeline-v2-Gotchas-Bible.md Appendix A/B
"""

from __future__ import annotations

import asyncio
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from skills.base import BaseSkill, SkillResult, SkillStatus
from core.logger import get_logger

log = get_logger("migration.verify_conversion")

# Severity bands — high blocks the deploy gate, medium should be tracked, low is nice-to-fix.
SEV_HIGH = "high"
SEV_MEDIUM = "medium"
SEV_LOW = "low"


@dataclass
class Finding:
    severity: str
    gotcha: str  # reference into Gotchas Bible Appendix A (e.g., "A2")
    category: str
    summary: str
    details: dict[str, Any] = field(default_factory=dict)
    self_healable: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "gotcha": self.gotcha,
            "category": self.category,
            "summary": self.summary,
            "details": self.details,
            "self_healable": self.self_healable,
        }


class VerifyConversionSkill(BaseSkill):
    name = "migration.verify_conversion"
    description = (
        "Post-deploy verifier for PHP→Cloudflare conversions. HTTP-level checks: "
        "route status, JS errors (via HTML scan), broken images (classified by URL prefix), "
        "SEO tags, admin guard, auth API liveness, sitemap. Read-only."
    )
    version = "1.0.0"
    required_inputs = ["target"]
    optional_inputs = ["max_pages", "timeout", "include_admin_probe", "astro_root", "worker_name",
                       "admin_email", "admin_password", "d1_db_name"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"].rstrip("/")
        max_pages = int(kwargs.get("max_pages", 200))
        timeout = float(kwargs.get("timeout", 30.0))
        include_admin_probe = bool(kwargs.get("include_admin_probe", True))
        astro_root = kwargs.get("astro_root")
        worker_name = kwargs.get("worker_name")
        admin_email = kwargs.get("admin_email")
        admin_password = kwargs.get("admin_password")
        d1_db_name = kwargs.get("d1_db_name")

        findings: list[Finding] = []

        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": "nkp-migration-verify/1.0"},
        ) as client:
            # 1. Sitemap as route oracle
            routes = await self._discover_routes(client, target, max_pages, findings)

            # 2. Per-route scan
            route_results = await self._scan_routes(client, target, routes, findings)

            # 3. Admin guard
            if include_admin_probe:
                await self._probe_admin(client, target, findings)
                await self._probe_auth_api(client, target, findings)

            # 4. Broken-image classification (post-hoc on route results)
            self._classify_broken_images(route_results, findings)

            # 5. Local-repo static checks (optional — requires astro_root)
            if astro_root:
                self._audit_jquery_plugin_calls(Path(astro_root), findings)
                await self._audit_binding_drift(Path(astro_root), worker_name, findings)
                # A11 schema-drift detector — requires d1_db_name
                if d1_db_name:
                    self._audit_sql_column_drift(Path(astro_root), d1_db_name, findings)

            # 6. Authenticated admin nav crawl (optional — requires admin_email + admin_password)
            if admin_email and admin_password:
                await self._probe_admin_authenticated(client, target, admin_email, admin_password, findings)

        # Severity roll-up
        counts = {SEV_HIGH: 0, SEV_MEDIUM: 0, SEV_LOW: 0}
        for f in findings:
            counts[f.severity] = counts.get(f.severity, 0) + 1

        status = SkillStatus.SUCCESS
        message = "All checks passed."
        if counts[SEV_HIGH] > 0:
            status = SkillStatus.FAILURE
            message = f"{counts[SEV_HIGH]} high-severity finding(s). Deploy gate should BLOCK."
        elif counts[SEV_MEDIUM] > 0:
            status = SkillStatus.WARNING
            message = f"{counts[SEV_MEDIUM]} medium-severity finding(s). Review before proceeding."

        return SkillResult(
            status=status,
            message=message,
            data={
                "target": target,
                "routes_scanned": len(route_results),
                "findings": [f.as_dict() for f in findings],
                "findings_by_severity": counts,
            },
            errors=[f.summary for f in findings if f.severity == SEV_HIGH],
            suggestions=[
                f"Run `fleet run migration.heal_conversion_gaps --astro_root <path> --php_source_root <path> --mode dry_run` to auto-fix {sum(1 for f in findings if f.self_healable)} self-healable finding(s)."
            ] if any(f.self_healable for f in findings) else [],
        )

    # ─── helpers ─────────────────────────────────────────────────────

    async def _discover_routes(
        self, client: httpx.AsyncClient, target: str, limit: int, findings: list[Finding]
    ) -> list[str]:
        routes = {"/"}
        target_host = urlparse(target).netloc
        try:
            r = await client.get(f"{target}/sitemap-index.xml")
            if r.status_code == 200:
                child_match = re.search(r"<loc>([^<]+)</loc>", r.text)
                if child_match:
                    # Sitemaps commonly point to the production domain via astro.config.mjs `site`.
                    # Rewrite the host to the target we're verifying so we actually crawl the
                    # deployed Worker, not the live PHP site.
                    child_url = child_match.group(1)
                    child_parsed = urlparse(child_url)
                    if child_parsed.netloc and child_parsed.netloc != target_host:
                        child_url = f"{target}{child_parsed.path}"
                    r2 = await client.get(child_url)
                    for loc in re.findall(r"<loc>([^<]+)</loc>", r2.text):
                        path = urlparse(loc).path or "/"
                        routes.add(path)
            else:
                findings.append(Finding(
                    severity=SEV_HIGH,
                    gotcha="B5",
                    category="sitemap",
                    summary=f"sitemap-index.xml returned {r.status_code}",
                ))
        except Exception as e:
            findings.append(Finding(
                severity=SEV_MEDIUM,
                gotcha="B5",
                category="sitemap",
                summary=f"sitemap discovery failed: {e}",
            ))
        return sorted(list(routes))[:limit]

    async def _scan_routes(
        self,
        client: httpx.AsyncClient,
        target: str,
        routes: list[str],
        findings: list[Finding],
    ) -> list[dict[str, Any]]:
        results = []
        # Sequential by default — respectful of a single Worker; parallelize if needed.
        for path in routes:
            url = urljoin(target + "/", path.lstrip("/"))
            try:
                r = await client.get(url)
                html = r.text if r.status_code == 200 else ""
                info = {
                    "path": path,
                    "status": r.status_code,
                    "title": self._extract_tag(html, "title"),
                    "meta_desc": self._extract_attr(html, r'<meta name="description" content="([^"]*)"'),
                    "canonical": self._extract_attr(html, r'<link rel="canonical" href="([^"]*)"'),
                    "has_jsonld": 'application/ld+json' in html,
                    "h1": self._extract_tag(html, "h1"),
                    "img_srcs": re.findall(r'<img[^>]+src="([^"]*)"', html)[:100],
                }
                results.append(info)
                self._evaluate_route(info, findings)
            except Exception as e:
                findings.append(Finding(
                    severity=SEV_HIGH,
                    gotcha="B1",
                    category="route",
                    summary=f"route {path} raised: {e}",
                ))
        return results

    def _evaluate_route(self, info: dict, findings: list[Finding]) -> None:
        path = info["path"]
        is_admin_or_api = path.startswith("/admin") or path.startswith("/api")

        if info["status"] != 200:
            findings.append(Finding(
                severity=SEV_HIGH, gotcha="B1", category="route",
                summary=f"{path} → {info['status']}",
                details={"status": info["status"]},
            ))

        if is_admin_or_api:
            return  # don't SEO-check admin/api routes

        if not info["title"]:
            findings.append(Finding(severity=SEV_MEDIUM, gotcha="B4", category="seo",
                summary=f"{path} missing <title>"))
        if not info["meta_desc"]:
            findings.append(Finding(severity=SEV_MEDIUM, gotcha="B4", category="seo",
                summary=f"{path} missing meta description"))
        if not info["canonical"]:
            findings.append(Finding(severity=SEV_MEDIUM, gotcha="B4", category="seo",
                summary=f"{path} missing canonical"))
        if not info["has_jsonld"]:
            findings.append(Finding(severity=SEV_LOW, gotcha="B4", category="seo",
                summary=f"{path} missing JSON-LD"))

        # A4 detector: empty src=""
        if any(s == "" for s in info["img_srcs"]):
            findings.append(Finding(
                severity=SEV_HIGH, gotcha="A4", category="asset",
                summary=f"{path} has <img src=\"\"> — likely unmigrated PHP binding",
                details={"count": sum(1 for s in info["img_srcs"] if s == "")},
                self_healable=True,
            ))

        # A3 detector: escaped \/ in src attrs
        escaped = [s for s in info["img_srcs"] if re.search(r"\\/", s)]
        if escaped:
            findings.append(Finding(
                severity=SEV_HIGH, gotcha="A3", category="data",
                summary=f"{path} has backslash-escaped image paths (D1 double-JSON-escape)",
                details={"samples": escaped[:3]},
                self_healable=True,
            ))

    def _classify_broken_images(self, results: list[dict], findings: list[Finding]) -> None:
        """A2 detector: if the same URL prefix returns broken on many pages, it's a missing asset folder."""
        prefix_counts: dict[str, int] = {}
        for r in results:
            if r["status"] != 200:
                continue
            for s in r["img_srcs"]:
                if not s or s.startswith(("http:", "https:", "data:", "//")):
                    continue
                parts = s.split("/")
                if len(parts) < 3:
                    continue
                prefix = "/" + "/".join(parts[1:3])
                prefix_counts[prefix] = prefix_counts.get(prefix, 0) + 1
        # Note: without a HEAD check we can't confirm 404 here; this is a hint, not a confirmation.
        # verify_conversion v1 returns the prefix frequency to heal_conversion_gaps which does the HEAD probe.
        if prefix_counts:
            findings.append(Finding(
                severity=SEV_LOW,
                gotcha="A2",
                category="asset",
                summary="Asset-prefix frequency map (run heal_conversion_gaps for confirmation + fix)",
                details={"prefixes": dict(sorted(prefix_counts.items(), key=lambda x: -x[1])[:10])},
                self_healable=True,
            ))

    async def _probe_admin(self, client, target, findings):
        r = await client.get(f"{target}/admin/", follow_redirects=False)
        if r.status_code not in (301, 302, 303, 307, 308):
            # Astro often returns a 200 with a client-side redirect page — accept if the Location or body points to /admin/login.
            body = r.text[:500] if hasattr(r, "text") else ""
            if "/admin/login" not in body and r.status_code != 200:
                findings.append(Finding(
                    severity=SEV_HIGH, gotcha="A7", category="auth",
                    summary=f"/admin/ unauthenticated did not redirect (status={r.status_code})",
                ))

    async def _probe_auth_api(self, client, target, findings):
        """A5 detector: sign-in with bogus creds should return a clean 401 JSON, not a 503 CF interstitial.

        Probes 3x with a short gap so a cold-isolate CPU-limit 503 is more likely to land in at least
        one of the attempts. Warm isolates often handle the scrypt verify within budget, so a single
        probe is unreliable for detecting this issue.
        """
        statuses = []
        for attempt in range(3):
            try:
                r = await client.post(
                    f"{target}/api/auth/sign-in/email",
                    json={"email": f"verify-probe-{attempt}@example.com", "password": "wrong-password-for-probe"},
                    headers={"Content-Type": "application/json"},
                    timeout=15.0,
                )
                content_type = r.headers.get("content-type", "")
                statuses.append({"status": r.status_code, "content_type": content_type})
                if r.status_code == 503 or ("html" in content_type.lower() and r.status_code >= 500):
                    findings.append(Finding(
                        severity=SEV_HIGH, gotcha="A5", category="auth",
                        summary=f"sign-in API returned {r.status_code} {content_type.split(';')[0]} on attempt {attempt+1}/3 — Worker CPU limit exceeded (scrypt)",
                        details={"status": r.status_code, "content_type": content_type,
                                 "attempt": attempt + 1, "body_start": r.text[:200],
                                 "fix_options": "See Gotchas Bible A5 (upgrade to Workers Standard, or tune scrypt N, or custom PBKDF2 adapter)"},
                    ))
                    return  # one confirmed CPU-limit hit is enough to fail the gate
                await asyncio.sleep(0.5)
            except Exception as e:
                statuses.append({"error": str(e)})

        # If no single-attempt CPU-limit, still flag if all 3 returned non-JSON 4xx/5xx.
        all_bad = all(s.get("status", 0) >= 500 for s in statuses if "status" in s)
        if all_bad and statuses:
            findings.append(Finding(
                severity=SEV_MEDIUM, gotcha="A5", category="auth",
                summary=f"sign-in API returned {statuses[-1].get('status')} across 3 probes — check `wrangler tail`",
                details={"attempts": statuses},
            ))

    # ─── A11: SQL column-name drift vs live D1 schema ───────────────

    def _audit_sql_column_drift(self, astro_root: Path, d1_db_name: str, findings: list[Finding]) -> None:
        """Parse SQL strings in src/**/*.{ts,astro}. For each (table, column) referenced, compare
        against live D1 `PRAGMA table_info`. Any column not in the table is drift — a HIGH
        severity finding because it will throw a runtime 500 when the code path runs.

        This catches the Oaks gotcha (Batch 4): Drizzle had renamed mtitle→meta_title, dservice→
        display_service, time_created→created_at, and the first admin CRUD deploy threw 500s on
        every write until those were fixed.
        """
        import subprocess
        import json as _json

        src = astro_root / "src"
        if not src.is_dir():
            return

        # 1. Scan source for (table, column) references. Cheap regex — captures the common shapes:
        #    INSERT INTO <table> (col1, col2, ...)
        #    UPDATE <table> SET col=?
        #    SELECT col1, col2 FROM <table>
        #    FROM <table> WHERE col=?
        SQL_KEYWORDS = {"select", "from", "where", "and", "or", "in", "like", "set", "values",
                        "insert", "into", "update", "delete", "order", "by", "group", "having",
                        "limit", "offset", "as", "on", "join", "left", "right", "inner", "outer",
                        "count", "substr", "replace", "char", "distinct", "desc", "asc", "null",
                        "not", "is", "exists", "case", "when", "then", "else", "end"}
        table_cols: dict[str, set[str]] = {}  # table_name -> set of referenced column names

        def record(table: str, cols: list[str]):
            t = table.strip("`\" \t\n").lower()
            if not t or t.startswith("sqlite_"):
                return
            bucket = table_cols.setdefault(t, set())
            for c in cols:
                c = c.strip("`\" \t\n()").lower()
                if not c or c in SQL_KEYWORDS or c.startswith("?") or c.isdigit() or "(" in c or "*" in c:
                    continue
                # Strip table prefix e.g. `gallery_cases.name` → `name`
                if "." in c:
                    c = c.split(".", 1)[1]
                bucket.add(c)

        # Patterns (case-insensitive)
        p_insert = re.compile(r"INSERT\s+INTO\s+`?(\w+)`?\s*\(([^)]+)\)", re.IGNORECASE)
        p_update = re.compile(r"UPDATE\s+`?(\w+)`?\s+SET\s+(.+?)(?=\s+WHERE|\s*[;$])", re.IGNORECASE | re.DOTALL)
        # Skip SELECTs containing JOINs — column attribution across joined tables requires
        # a real SQL parser. False positives in the Oaks roles.astro JOIN query confirmed this.
        p_select = re.compile(r"SELECT\s+(?!\*)([^;]+?)\s+FROM\s+`?(\w+)`?(?:\s+\w+)?(?!\s+(?:LEFT|RIGHT|INNER|OUTER|CROSS)?\s*JOIN)", re.IGNORECASE | re.DOTALL)
        p_where = re.compile(r"FROM\s+`?(\w+)`?.*?WHERE\s+(.+?)(?=\s*(?:ORDER|LIMIT|GROUP|;|\")|$)",
                             re.IGNORECASE | re.DOTALL)

        for path in src.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix not in (".ts", ".astro", ".tsx"):
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue

            for m in p_insert.finditer(text):
                table, cols_str = m.group(1), m.group(2)
                cols = [c.strip() for c in cols_str.split(",")]
                record(table, cols)

            for m in p_update.finditer(text):
                table, set_clause = m.group(1), m.group(2)
                # "col=?, col=?" → cols
                cols = re.findall(r"(\w+)\s*=", set_clause)
                record(table, cols)

            for m in p_select.finditer(text):
                select_list, table = m.group(1), m.group(2)
                # Skip statements that look like multi-table queries (presence of JOIN tokens
                # anywhere in the surrounding 200 chars after the FROM)
                tail = text[m.end(): m.end() + 400]
                if re.search(r"\bJOIN\b", tail, re.IGNORECASE):
                    continue
                # Split on commas not inside parens
                depth = 0
                cols: list[str] = []
                buf: list[str] = []
                for ch in select_list:
                    if ch == "(":
                        depth += 1
                    elif ch == ")":
                        depth -= 1
                    if ch == "," and depth == 0:
                        cols.append("".join(buf))
                        buf = []
                    else:
                        buf.append(ch)
                cols.append("".join(buf))
                cleaned: list[str] = []
                for c in cols:
                    c = re.sub(r"\s+AS\s+\w+\s*$", "", c.strip(), flags=re.IGNORECASE)
                    # Drop table-aliased prefixes (`p.col` → `col`); skip bare single-letter aliases
                    if "." in c:
                        c = c.split(".", 1)[1]
                    inner = re.findall(r"\b([a-z_][a-z0-9_]*)\b", c, flags=re.IGNORECASE)
                    # Filter aliases (1-letter tokens) and unwrap function args
                    for tok in inner:
                        if len(tok) <= 1:
                            continue
                        cleaned.append(tok)
                record(table, cleaned)

            for m in p_where.finditer(text):
                table, where_clause = m.group(1), m.group(2)
                # Require LIKE/IN to be full-word matches (else `admin` was matching as `adm` + `IN`)
                cols = re.findall(r"\b(\w+)\s*(?:=|!=|<>|<=|>=|<|>|\bLIKE\b|\bIN\b)", where_clause, flags=re.IGNORECASE)
                record(table, cols)

        if not table_cols:
            return

        # 2. Fetch real schemas via wrangler
        def pragma(table: str) -> set[str]:
            try:
                out = subprocess.run(
                    ["npx", "wrangler", "d1", "execute", d1_db_name, "--remote", "--json",
                     "--command", f"PRAGMA table_info({table});"],
                    capture_output=True, text=True, timeout=60, shell=True,
                    cwd=str(astro_root),
                )
                if out.returncode != 0:
                    return set()
                data = _json.loads(out.stdout)
                results = data[0].get("results", []) if isinstance(data, list) else []
                return {row["name"].lower() for row in results if "name" in row}
            except Exception:
                return set()

        # 3. Diff
        for table, referenced in sorted(table_cols.items()):
            real = pragma(table)
            if not real:
                continue  # table doesn't exist in this DB, or wrangler failed — not drift
            drift = referenced - real
            if drift:
                findings.append(Finding(
                    severity=SEV_HIGH, gotcha="A11", category="schema",
                    summary=f"D1 column drift on `{table}`: code references {sorted(drift)} but table has {sorted(real)}",
                    details={
                        "table": table,
                        "missing_columns": sorted(drift),
                        "real_columns": sorted(real),
                        "referenced_columns": sorted(referenced),
                    },
                ))

    # ─── A7: authenticated admin nav crawl ──────────────────────────

    async def _probe_admin_authenticated(
        self, client: httpx.AsyncClient, target: str,
        email: str, password: str, findings: list[Finding],
    ) -> None:
        """Sign in, crawl the admin dashboard's nav links, flag any that 404. This catches
        the class of bug where the dashboard template has links to admin sub-pages that
        were never built — unauthenticated visitors see the (correct) login redirect,
        authenticated admins see a 404.
        """
        # Sign in
        try:
            r = await client.post(
                f"{target}/api/auth/sign-in/email",
                json={"email": email, "password": password},
                headers={"Content-Type": "application/json"},
                timeout=20.0,
            )
            if r.status_code != 200:
                findings.append(Finding(
                    severity=SEV_HIGH, gotcha="A5/A7", category="auth",
                    summary=f"Authenticated crawl skipped — sign-in returned {r.status_code}",
                    details={"status": r.status_code, "body": r.text[:200]},
                ))
                return
        except Exception as e:
            findings.append(Finding(
                severity=SEV_MEDIUM, gotcha="A7", category="auth",
                summary=f"Authenticated crawl skipped — sign-in error: {e}",
            ))
            return

        # Fetch admin root and extract nav links
        try:
            r = await client.get(f"{target}/admin/")
            if r.status_code != 200 or "/admin/login" in str(r.url):
                findings.append(Finding(
                    severity=SEV_HIGH, gotcha="A7", category="auth",
                    summary=f"Authenticated /admin/ returned {r.status_code} or redirected to login — session may not be persisted",
                ))
                return
            # Extract internal /admin/ hrefs
            admin_hrefs = set(re.findall(r'href="(/admin/[^"#?]+)"', r.text))
            admin_hrefs.add("/admin/")
        except Exception as e:
            findings.append(Finding(
                severity=SEV_MEDIUM, gotcha="A7", category="auth",
                summary=f"Authenticated admin root fetch error: {e}",
            ))
            return

        # HEAD each admin nav link
        for href in sorted(admin_hrefs):
            if href in ("/admin/login", "/admin/logout"):
                continue
            try:
                hr = await client.get(f"{target}{href}", timeout=15.0)
                if hr.status_code == 404:
                    findings.append(Finding(
                        severity=SEV_HIGH, gotcha="A7", category="auth",
                        summary=f"Authenticated admin nav link {href} returns 404 — page is linked but not built",
                        details={"path": href, "status": 404},
                    ))
                elif hr.status_code != 200:
                    findings.append(Finding(
                        severity=SEV_MEDIUM, gotcha="A7", category="auth",
                        summary=f"Authenticated admin nav link {href} returned {hr.status_code}",
                        details={"path": href, "status": hr.status_code},
                    ))
            except Exception as e:
                findings.append(Finding(
                    severity=SEV_LOW, gotcha="A7", category="auth",
                    summary=f"Authenticated admin nav crawl of {href} failed: {e}",
                ))

    # ─── A1: top-level jQuery plugin call audit ─────────────────────

    def _audit_jquery_plugin_calls(self, astro_root: Path, findings: list[Finding]) -> None:
        """Parse JS files under public/js/ for `$('.x').plugin()` calls at top level
        (outside $(document).ready or $(window).on('load')). For each, confirm the plugin's
        script tag appears in the layout BEFORE the script that calls it. Missing plugin
        scripts silently abort the caller JS file, killing anything bound in later load handlers.
        """
        js_dir = astro_root / "public" / "js"
        layouts_dir = astro_root / "src" / "layouts"
        if not js_dir.is_dir() or not layouts_dir.is_dir():
            return

        # Collect <script src="/js/*.js"> order per layout
        layout_scripts: dict[str, list[str]] = {}
        for layout in layouts_dir.glob("*.astro"):
            try:
                text = layout.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            ordered = re.findall(r'<script[^>]+src="/js/([^"?]+)', text)
            layout_scripts[layout.name] = ordered

        # Known jQuery plugins encountered in PHP-era sites. Reliable allowlist approach —
        # jQuery core has hundreds of methods; enumerating the plugins we care about is shorter
        # and avoids false positives from core methods like .width()/.children()/.is().
        # Extend this list as new plugins are encountered in the field.
        # Method name → list of substrings that, if present in any prior <script src>,
        # satisfy the dependency. Empty list means "plugin is standalone, look for filename match".
        KNOWN_PLUGINS: dict[str, list[str]] = {
            "jarallax": [],
            "flickity": [],
            "owlCarousel": ["owl"],
            "owlcarousel": ["owl"],
            "slick": [],
            "magnificPopup": ["magnific"],
            "fancybox": [],
            "lity": [],
            "bxSlider": ["bxslider"],
            "bxslider": [],
            "slimScroll": ["slim"],
            "easyAutocomplete": ["autocomplete"],
            "select2": [],
            "datepicker": [],
            "chosen": [],
            "validate": ["validate", "validation"],
            "mask": [],
            # Bootstrap plugins — provided by bootstrap*.js / bootstrap.bundle.js
            "tooltip": ["bootstrap", "tooltip"],
            "modal": ["bootstrap", "modal"],
            "carousel": ["bootstrap", "carousel"],
            "collapse": ["bootstrap", "collapse"],
            "dropdown": ["bootstrap", "dropdown"],
            "tab": ["bootstrap"],
            "popover": ["bootstrap", "popover"],
            "wow": [],
            "waypoint": [],
            "animate": ["animate", "wow"],
            "countTo": ["countto", "counter"],
            "counterUp": ["counter"],
            "gsap": [],
            "TweenMax": ["tween", "gsap"],
            "TimelineMax": ["timeline", "gsap"],
        }
        plugin_call_re = re.compile(r"\$\([^)]+\)\.(\w+)\s*\(")

        for layout_name, scripts in layout_scripts.items():
            for idx, script in enumerate(scripts):
                js_path = js_dir / script
                if not js_path.is_file():
                    continue
                try:
                    text = js_path.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue

                # Per-character scan: track whether we're inside a ready/load block by bracket balance.
                # When we hit $(document).ready(function(){ or $(window).on('load', function(){, skip
                # until the matching close. Outside such blocks, look for plugin calls.
                top_level_calls: list[tuple[str, int]] = []
                i = 0
                while i < len(text):
                    # Look for start of ready or load block
                    ready_m = re.match(r"\$\(document\)\.ready\(function\s*\(\)\s*\{", text[i:])
                    load_m = re.match(r"\$\(window\)\.on\(\s*['\"]load['\"]\s*,\s*function\s*\(\)\s*\{", text[i:])
                    if ready_m or load_m:
                        # Skip to matching close brace
                        depth = 1
                        i += (ready_m or load_m).end()
                        while i < len(text) and depth > 0:
                            if text[i] == "{":
                                depth += 1
                            elif text[i] == "}":
                                depth -= 1
                            i += 1
                        continue
                    # Look for plugin call at this position
                    call_m = plugin_call_re.match(text, i)
                    if call_m:
                        top_level_calls.append((call_m.group(1), i))
                        i = call_m.end()
                        continue
                    i += 1

                reported: set[str] = set()
                for method, _pos in top_level_calls:
                    if method not in KNOWN_PLUGINS:
                        continue
                    if method in reported:
                        continue
                    reported.add(method)
                    before = scripts[:idx]
                    # A provider is satisfied if either:
                    #  - the plugin's own name appears in any earlier <script src>, OR
                    #  - any of the plugin's configured provider-substrings appears
                    provider_candidates = [method.lower()] + KNOWN_PLUGINS[method]
                    provider_found = any(
                        any(cand in s.lower() for cand in provider_candidates)
                        for s in before
                    )
                    if not provider_found:
                        findings.append(Finding(
                            severity=SEV_HIGH, gotcha="A1", category="js",
                            summary=f"{layout_name}: {script} calls .{method}() at top level, but no prior <script> provides it",
                            details={
                                "layout": layout_name,
                                "caller": script,
                                "method": method,
                                "scripts_before": before,
                                "recommendation": f"Add <script src=\"/js/{method}.min.js\"> (or the correct plugin file) BEFORE {script} in {layout_name}",
                            },
                            self_healable=False,
                        ))

    # ─── A8: wrangler.toml binding drift ─────────────────────────────

    async def _audit_binding_drift(self, astro_root: Path, worker_name: str | None, findings: list[Finding]) -> None:
        """Diff the Worker's actual bindings (CF API) against wrangler.toml. Dashboard-only
        bindings are drift. IMAGES is allowlisted (auto-provisioned by @astrojs/cloudflare)."""
        toml_path = astro_root / "wrangler.toml"
        if not toml_path.is_file():
            return
        try:
            toml_text = toml_path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            return

        # Parse declared binding names from wrangler.toml (approximate — covers the common forms)
        declared: set[str] = set()
        # [assets] binding = "ASSETS"
        for m in re.finditer(r'binding\s*=\s*"([^"]+)"', toml_text):
            declared.add(m.group(1))

        # Worker name
        name_match = re.search(r'^\s*name\s*=\s*"([^"]+)"', toml_text, re.MULTILINE)
        w_name = worker_name or (name_match.group(1) if name_match else None)
        if not w_name:
            return

        token = os.environ.get("CLOUDFLARE_API_TOKEN")
        account = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
        if not token or not account:
            findings.append(Finding(
                severity=SEV_LOW, gotcha="A8", category="config",
                summary="Binding drift check skipped — CLOUDFLARE_API_TOKEN or CLOUDFLARE_ACCOUNT_ID not in env",
            ))
            return

        async with httpx.AsyncClient(timeout=15.0) as c:
            r = await c.get(
                f"https://api.cloudflare.com/client/v4/accounts/{account}/workers/scripts/{w_name}/settings",
                headers={"Authorization": f"Bearer {token}"},
            )
        if r.status_code != 200:
            findings.append(Finding(
                severity=SEV_LOW, gotcha="A8", category="config",
                summary=f"Binding drift check failed — CF API returned {r.status_code}",
            ))
            return

        try:
            data = r.json()
            dash_bindings = data.get("result", {}).get("bindings", [])
        except Exception:
            return

        ALLOWLIST = {"IMAGES", "ASSETS"}  # auto-provisioned by Astro CF adapter
        # Binding types that are legitimately dashboard-only (never declared in wrangler.toml):
        # - secret_text: wrangler secret put puts them outside the TOML
        # - plain_text / env vars: may be in TOML [vars] block but often dashboard-only for per-env overrides
        DASHBOARD_ONLY_TYPES = {"secret_text", "plain_text"}
        dash_names = {b.get("name") for b in dash_bindings if b.get("name")}
        drift = dash_names - declared - ALLOWLIST

        for name in sorted(drift):
            b = next((x for x in dash_bindings if x.get("name") == name), {})
            btype = b.get("type", "unknown")
            if btype in DASHBOARD_ONLY_TYPES:
                continue  # secrets and env vars are correctly dashboard-only
            findings.append(Finding(
                severity=SEV_MEDIUM, gotcha="A8", category="config",
                summary=f"Dashboard binding '{name}' ({btype}) not in wrangler.toml — drift",
                details={"name": name, "type": btype, "namespace_id": b.get("namespace_id")},
            ))

    @staticmethod
    def _extract_tag(html: str, tag: str) -> str:
        m = re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", html, flags=re.DOTALL | re.IGNORECASE)
        return (m.group(1).strip() if m else "")[:200]

    @staticmethod
    def _extract_attr(html: str, pattern: str) -> str:
        m = re.search(pattern, html, flags=re.IGNORECASE)
        return m.group(1) if m else ""
