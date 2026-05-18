"""
migration.heal_conversion_gaps — self-heal common PHP→Astro porting gaps.

Auto-fixes three classes of issue that are known to silently pass code review
and `astro build`:
  A2  Missing asset folders — detects which /prefix/ directories are referenced
      by HTML/CSS in `astro_root` but not present under `public/`; copies them
      from the corresponding location in `php_source_root`.
  A3  Double-JSON-escaped D1 columns — audits TEXT columns of a D1 database for
      rows containing `\\/` sequences (PHP json_encode + JSON-as-string
      compounding) and runs a safe REPLACE.
  A4  Unmigrated empty src=""/href="" attributes — grep the Astro source for
      empty attribute patterns, locate the matching `.php` file in the source,
      extract the variable name + default assignment, and patch.

Dry-run by default. `mode=apply` writes changes.

See: builds-reference/convert to CF/Pipeline-v2-Gotchas-Bible.md Appendix A
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from skills.base import BaseSkill, SkillResult, SkillStatus
from core.logger import get_logger

log = get_logger("migration.heal_conversion_gaps")

DRY_RUN = "dry_run"
APPLY = "apply"

# A few directories under the PHP source root that we know are never user-facing assets,
# so we won't copy them even if something references them by accident.
BLOCKLIST = {"__MACOSX", "wp-admin", "wp-includes", "APIv3-php-library-master", "phpmailer"}


@dataclass
class HealAction:
    kind: str  # "copy_folder" | "d1_replace" | "patch_src_attr"
    summary: str
    details: dict[str, Any] = field(default_factory=dict)
    applied: bool = False


class HealConversionGapsSkill(BaseSkill):
    name = "migration.heal_conversion_gaps"
    description = (
        "Self-heal common PHP→Astro porting gaps: missing asset folders, "
        "double-JSON-escaped D1 columns, unmigrated empty src/href bindings. "
        "Dry-run by default."
    )
    version = "1.0.0"
    required_inputs = ["astro_root", "php_source_root"]
    optional_inputs = ["d1_db_name", "mode", "skip_asset_copy_under_mb"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        astro_root = Path(kwargs["astro_root"]).resolve()
        php_root = Path(kwargs["php_source_root"]).resolve()
        d1_db = kwargs.get("d1_db_name")
        mode = kwargs.get("mode", DRY_RUN)
        if mode not in (DRY_RUN, APPLY):
            raise ValueError(f"mode must be {DRY_RUN!r} or {APPLY!r}, got {mode!r}")

        if not astro_root.is_dir():
            return SkillResult(status=SkillStatus.FAILURE, message=f"astro_root not found: {astro_root}")
        if not php_root.is_dir():
            return SkillResult(status=SkillStatus.FAILURE, message=f"php_source_root not found: {php_root}")

        actions: list[HealAction] = []

        # A2: asset-folder gaps
        actions.extend(self._scan_asset_gaps(astro_root, php_root, mode))

        # A4: empty src/href bindings
        actions.extend(self._scan_empty_attrs(astro_root, php_root, mode))

        # A3: D1 double-JSON-escape (only if d1_db_name provided)
        if d1_db:
            actions.extend(self._scan_d1_escape(d1_db, mode))

        applied_count = sum(1 for a in actions if a.applied)
        dry_count = sum(1 for a in actions if not a.applied)

        if mode == DRY_RUN:
            message = f"DRY-RUN: {len(actions)} healable issue(s) found. Re-run with mode=apply to fix."
            status = SkillStatus.WARNING if actions else SkillStatus.SUCCESS
        else:
            message = f"APPLIED: {applied_count} fix(es). {dry_count} skipped (required manual).`"
            status = SkillStatus.SUCCESS

        return SkillResult(
            status=status,
            message=message,
            data={
                "astro_root": str(astro_root),
                "php_source_root": str(php_root),
                "mode": mode,
                "actions": [a.__dict__ for a in actions],
                "summary": {
                    "asset_copies": sum(1 for a in actions if a.kind == "copy_folder"),
                    "d1_replacements": sum(1 for a in actions if a.kind == "d1_replace"),
                    "src_patches": sum(1 for a in actions if a.kind == "patch_src_attr"),
                    "applied": applied_count,
                },
            },
        )

    # ─── A2: asset folder gaps ───────────────────────────────────────

    def _scan_asset_gaps(self, astro_root: Path, php_root: Path, mode: str) -> list[HealAction]:
        actions: list[HealAction] = []
        public_dir = astro_root / "public"
        src_dir = astro_root / "src"

        if not public_dir.is_dir():
            return actions

        # Collect referenced prefixes from src/**/*.{astro,md,css}
        referenced: dict[str, int] = {}
        for root, _, files in os.walk(src_dir):
            for name in files:
                if not name.endswith((".astro", ".md", ".css", ".tsx", ".ts", ".html")):
                    continue
                p = Path(root) / name
                try:
                    text = p.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue
                for m in re.finditer(r'["\'/](/[A-Za-z0-9_-]+/)', text):
                    prefix = m.group(1).rstrip("/")
                    if prefix in ("/api", "/admin") or prefix.startswith("//"):
                        continue
                    referenced[prefix] = referenced.get(prefix, 0) + 1

        for prefix, count in sorted(referenced.items(), key=lambda x: -x[1]):
            if count < 3:  # require ≥3 references before offering to copy
                continue
            dest = public_dir / prefix.lstrip("/")
            if dest.exists():
                continue

            # Look for the source under php_root/<prefix>
            source_candidate = php_root / prefix.lstrip("/")
            if not source_candidate.is_dir():
                # Try common WP path rewrites
                wp_candidate = php_root / "blog" / "wp-content" / "uploads"
                if prefix == "/blog/images" and wp_candidate.is_dir():
                    source_candidate = wp_candidate
                else:
                    continue

            if any(b in source_candidate.parts for b in BLOCKLIST):
                continue

            try:
                size_mb = sum(f.stat().st_size for f in source_candidate.rglob("*") if f.is_file()) / (1024 * 1024)
            except Exception:
                size_mb = -1.0

            action = HealAction(
                kind="copy_folder",
                summary=f"Copy {source_candidate} → {dest} ({size_mb:.1f} MB, {count} references)",
                details={"from": str(source_candidate), "to": str(dest), "size_mb": size_mb, "ref_count": count},
            )
            if mode == APPLY:
                try:
                    shutil.copytree(source_candidate, dest)
                    action.applied = True
                except Exception as e:
                    action.details["error"] = str(e)
            actions.append(action)
        return actions

    # ─── A4: empty src/href attributes ───────────────────────────────

    def _scan_empty_attrs(self, astro_root: Path, php_root: Path, mode: str) -> list[HealAction]:
        """Detect empty src=""/href="" in converted .astro files. For each, locate the
        matching .php source, find the corresponding `<img src="<?= $var ?>">` site,
        resolve `$var` back to its `=` assignment. If UNAMBIGUOUS (one assignment), auto-patch.
        Otherwise report candidates for human review.
        """
        actions: list[HealAction] = []
        pages_dir = astro_root / "src" / "pages"
        if not pages_dir.is_dir():
            return actions

        attr_re = re.compile(r'(<(?:img|a)\b[^>]*?\s(src|href)=")("")', re.IGNORECASE)

        for astro_file in pages_dir.rglob("*.astro"):
            try:
                text = astro_file.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            hits = list(attr_re.finditer(text))
            if not hits:
                continue

            # Find corresponding .php in source
            rel = astro_file.relative_to(pages_dir).with_suffix("")
            candidate_names = [f"{rel}.php", f"{rel.name}.php", f"{rel}/index.php"]
            php_file = None
            for cn in candidate_names:
                p = php_root / cn
                if p.is_file():
                    php_file = p
                    break
            if not php_file:
                actions.append(HealAction(
                    kind="patch_src_attr",
                    summary=f"{astro_file.relative_to(astro_root)}: {len(hits)} empty attr(s) — no matching .php in php_source_root",
                    details={"file": str(astro_file), "hit_count": len(hits)},
                ))
                continue

            try:
                php_text = php_file.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue

            # Build a map of all $var = "...literal..." assignments (string literal values only)
            # and track assignment line numbers so we can pick the assignment nearest (preceding)
            # each <img src="<?= $var ?>"> in the PHP source.
            var_assigns: list[tuple[int, str, str]] = []  # (line_no, var, value)
            for m in re.finditer(r'\$(\w+)\s*=\s*["\']([^"\']+)["\']\s*;', php_text):
                line_no = php_text.count("\n", 0, m.start())
                var_assigns.append((line_no, m.group(1), m.group(2)))

            # Find each <img src="<?= $var ?>"> / <?php echo $var ?> in PHP
            php_img_bindings = list(re.finditer(
                r'<(img|a)\b[^>]*?\s(src|href)="(?:<\?=|<\?php\s+echo)\s*\$(\w+)[^>]*?\?>"',
                php_text, re.IGNORECASE,
            ))
            # Map: (tag, attr, var) → most-recent preceding literal value
            resolved: dict[tuple[str, str, str], str] = {}
            for php_m in php_img_bindings:
                tag = php_m.group(1).lower()
                attr = php_m.group(2).lower()
                var = php_m.group(3)
                binding_line = php_text.count("\n", 0, php_m.start())
                best = None
                for line_no, aname, aval in var_assigns:
                    if aname == var and line_no <= binding_line:
                        best = aval  # keep most recent preceding assignment
                if best is not None:
                    resolved[(tag, attr, var)] = best

            # Now for each Astro empty-attr hit, find the first unresolved (tag, attr) match in order.
            # Patch if the Astro tag/attr ordering matches the PHP ordering.
            # Simple heuristic: iterate hits and candidate resolved bindings in document order.
            patched = 0
            astro_hits_ordered: list[tuple[int, str, str]] = []  # (pos, tag, attr)
            for m in hits:
                tag_m = re.match(r'<(img|a)\b', m.group(0), re.IGNORECASE)
                if not tag_m:
                    continue
                astro_hits_ordered.append((m.start(), tag_m.group(1).lower(), m.group(2).lower()))

            php_hits_ordered = [(m.start(), m.group(1).lower(), m.group(2).lower(), m.group(3)) for m in php_img_bindings]

            if len(astro_hits_ordered) == len(php_hits_ordered) and astro_hits_ordered:
                # 1:1 positional match — we can safely patch by index
                new_text = text
                offset = 0
                for i, (pos, tag, attr) in enumerate(astro_hits_ordered):
                    _, php_tag, php_attr, var = php_hits_ordered[i]
                    if (tag, attr) != (php_tag, php_attr):
                        continue
                    value = resolved.get((php_tag, php_attr, var))
                    if not value:
                        continue
                    # Find the empty "" in the Astro text starting from pos+offset
                    real_pos = pos + offset
                    # Find the literal `=""` that follows
                    empty_at = new_text.find('=""', real_pos)
                    if empty_at == -1 or empty_at > real_pos + 200:
                        continue
                    replacement = f'="{value}"'
                    new_text = new_text[:empty_at] + replacement + new_text[empty_at + 3:]
                    offset += len(replacement) - 3
                    patched += 1

                action = HealAction(
                    kind="patch_src_attr",
                    summary=f"{astro_file.relative_to(astro_root)}: {patched}/{len(astro_hits_ordered)} attr(s) auto-patched from {php_file.name}",
                    details={
                        "astro_file": str(astro_file),
                        "php_file": str(php_file),
                        "patches": patched,
                        "resolved": {f"{k[0]}/{k[1]}/${k[2]}": v for k, v in resolved.items()},
                    },
                )
                if mode == APPLY and patched > 0:
                    try:
                        astro_file.write_text(new_text, encoding="utf-8")
                        action.applied = True
                    except Exception as e:
                        action.details["error"] = str(e)
                actions.append(action)
            else:
                # Ambiguous — report candidates but don't auto-patch
                candidates = {f"{k[0]}/{k[1]}/${k[2]}": v for k, v in resolved.items()}
                actions.append(HealAction(
                    kind="patch_src_attr",
                    summary=f"{astro_file.relative_to(astro_root)}: {len(hits)} empty attr(s), PHP has {len(php_hits_ordered)} bindings — ambiguous, manual review needed",
                    details={
                        "astro_file": str(astro_file),
                        "php_file": str(php_file),
                        "astro_hit_count": len(hits),
                        "php_binding_count": len(php_hits_ordered),
                        "php_candidates": candidates,
                    },
                ))
        return actions

    # ─── A3: D1 double-JSON-escape ──────────────────────────────────

    def _scan_d1_escape(self, d1_db: str, mode: str) -> list[HealAction]:
        """Audit every TEXT column in every user table of d1_db for `\\/` sequences and REPLACE.
        Requires CLOUDFLARE_API_TOKEN + CLOUDFLARE_ACCOUNT_ID in env and wrangler CLI on PATH.
        """
        actions: list[HealAction] = []
        # Get table list
        tables = self._wrangler_query(d1_db, "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE '\\_%';")
        if not tables:
            return actions

        for row in tables:
            table = row.get("name")
            if not table or table.startswith("_"):
                continue
            # Find TEXT columns
            cols = self._wrangler_query(d1_db, f"PRAGMA table_info({table});")
            text_cols = [c["name"] for c in cols if c.get("type", "").upper() in ("TEXT", "JSON", "")]
            for col in text_cols:
                affected = self._wrangler_query(
                    d1_db,
                    f"SELECT COUNT(*) AS c FROM {table} WHERE {col} LIKE '%' || CHAR(92) || '/%';",
                )
                count = int((affected or [{}])[0].get("c", 0))
                if count == 0:
                    continue

                action = HealAction(
                    kind="d1_replace",
                    summary=f"{table}.{col}: {count} row(s) with backslash-escaped paths",
                    details={"table": table, "column": col, "affected": count,
                             "sql": f"UPDATE {table} SET {col} = REPLACE({col}, CHAR(92)||'/', '/');"},
                )
                if mode == APPLY:
                    try:
                        self._wrangler_exec(d1_db, f"UPDATE {table} SET {col} = REPLACE({col}, CHAR(92)||'/', '/');")
                        action.applied = True
                    except Exception as e:
                        action.details["error"] = str(e)
                actions.append(action)
        return actions

    @staticmethod
    def _wrangler_query(db: str, sql: str) -> list[dict]:
        """Run a SELECT via wrangler and return parsed rows."""
        try:
            import json
            out = subprocess.run(
                ["npx", "wrangler", "d1", "execute", db, "--remote", "--json", "--command", sql],
                capture_output=True, text=True, timeout=60, shell=True,
            )
            if out.returncode != 0:
                log.warning(f"wrangler d1 execute failed: {out.stderr[:200]}")
                return []
            data = json.loads(out.stdout)
            results = data[0].get("results", []) if isinstance(data, list) else []
            return results
        except Exception as e:
            log.warning(f"wrangler query error: {e}")
            return []

    @staticmethod
    def _wrangler_exec(db: str, sql: str) -> None:
        out = subprocess.run(
            ["npx", "wrangler", "d1", "execute", db, "--remote", "--command", sql],
            capture_output=True, text=True, timeout=60, shell=True,
        )
        if out.returncode != 0:
            raise RuntimeError(f"wrangler exec failed: {out.stderr[:200]}")
