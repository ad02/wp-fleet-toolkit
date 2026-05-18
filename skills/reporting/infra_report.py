"""Fleet-wide infrastructure performance report with month-over-month trending."""

from datetime import datetime, timedelta
from skills.base import BaseSkill, SkillResult, SkillStatus
from skills.reporting.renderer import ReportRenderer
from skills.reporting.snapshot import SnapshotManager
from core.logger import get_logger

log = get_logger("reporting.infra_report")

# Human-readable labels for O2O check names
CHECK_LABELS = {
    "ssl_strict": "SSL mode not set to Strict",
    "always_https": "Always Use HTTPS not enabled",
    "rocket_loader_off": "Rocket Loader not disabled",
    "early_hints_on": "Early Hints not enabled",
    "hsts": "HSTS header not configured",
    "smart_tiered_cache_on": "Smart Tiered Cache not enabled",
    "cache_rule_exists": "O2O cache rules not configured",
    "www_dns_correct": "WWW DNS record not pointing to WP Engine",
    "apo_disabled": "APO not disabled",
    "waf_non_us_challenge": "WAF non-US challenge rule missing",
}


class InfraReportSkill(BaseSkill):
    name = "reporting.infrastructure_performance"
    description = (
        "Generate Cloudflare & WP Engine performance report: "
        "O2O compliance, account health, and infrastructure alerts with month-over-month trending"
    )
    required_inputs = ["target"]
    optional_inputs = ["data"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"]
        data = kwargs.get("data")

        today = datetime.now().strftime("%Y-%m-%d")

        try:
            # ---- Collect data (or use pre-supplied) ----
            if data:
                collected = data
            else:
                collected = await self._collect_data(target)

            # ---- Build snapshot and save ----
            snapshot = {
                "date": today,
                "site_status": collected.get("site_status", {}),
                "mainwp": collected.get("mainwp", {}),
                "wpe": collected["wpe"],
                "cloudflare": collected["cloudflare"],
                "cf_analytics": collected.get("cf_analytics", {}),
            }

            snap_mgr = SnapshotManager()
            snap_path = snap_mgr.save(snapshot)
            log.info("Snapshot saved: %s", snap_path)

            # ---- Load previous snapshot and compute deltas ----
            previous = snap_mgr.load_previous(today)
            deltas = snap_mgr.compute_deltas(snapshot, previous)
            has_previous = previous is not None

            if has_previous:
                prev_date = previous["date"]
                period = f"{prev_date} \u2192 {today}"
                log.info("Comparing against previous snapshot: %s", prev_date)
            else:
                period = today

            # ---- Build action items from current data ----
            action_items = self._build_action_items(collected)

            # ---- Render report ----
            renderer = ReportRenderer()
            self._register_filters(renderer)

            cf = collected["cloudflare"]

            # Sort accounts by compliance ascending (worst first)
            cf_by_account_sorted = sorted(
                cf.get("by_account", {}).items(),
                key=lambda x: x[1].get("compliance_pct", 0),
            )

            # Count accounts below 50% compliance
            accounts_below_50 = sum(
                1 for _, a in cf_by_account_sorted if a.get("compliance_pct", 0) < 50
            )

            # Build executive summary
            site_status = collected.get("site_status", {})
            mainwp = collected.get("mainwp", {})
            cf_analytics = collected.get("cf_analytics", {})
            o2o_baseline = collected.get("o2o_baseline", {})

            executive_summary = self._build_executive_summary(
                site_status, cf, collected["wpe"], accounts_below_50, mainwp,
                cf_analytics,
            )

            # Build WPE alerts from flagged sites
            wpe_alerts = collected.get("wpe", {}).get("alerts", [])
            php_errors = collected.get("wpe", {}).get("php_errors", [])

            # Build O2O improvement comparison from baseline
            o2o_improvement = []
            if o2o_baseline and o2o_baseline.get("failure_counts"):
                current_checks = {c["name"]: c["count"] for c in cf.get("top_failing_checks", [])}
                for check_name, label in CHECK_LABELS.items():
                    prev_count = o2o_baseline["failure_counts"].get(check_name, 0)
                    curr_count = current_checks.get(check_name, 0)
                    if prev_count == 0:
                        continue  # skip checks not in previous audit
                    diff = curr_count - prev_count
                    if diff < 0:
                        change_text = f"\u2193 {abs(diff)} fewer"
                        improved = True
                        worsened = False
                    elif diff > 0:
                        change_text = f"\u2191 {diff} more"
                        improved = False
                        worsened = True
                    else:
                        change_text = "\u2194 No change"
                        improved = False
                        worsened = False
                    o2o_improvement.append({
                        "label": label,
                        "previous": prev_count,
                        "current": curr_count,
                        "change_text": change_text,
                        "improved": improved,
                        "worsened": worsened,
                    })

            report_data = {
                "report_date": datetime.now().strftime("%B %d, %Y"),
                "period": period,
                "has_previous": has_previous,
                "site_status": site_status,
                "mainwp": mainwp,
                "wpe": collected["wpe"],
                "cf": cf,
                "cf_by_account_sorted": cf_by_account_sorted,
                "accounts_below_50": accounts_below_50,
                "executive_summary": executive_summary,
                "wpe_alerts": wpe_alerts,
                "php_errors": php_errors,
                "deltas": deltas,
                "action_items": action_items,
                "cf_analytics": cf_analytics,
                "o2o_baseline": o2o_baseline,
                "o2o_improvement": o2o_improvement,
                "collection_errors": collected.get("collection_errors", []),
            }

            html = renderer.render_html("infra.html", report_data)
            filename = f"infra-report-{today}.html"
            saved = renderer.save(html, "data/reports", filename, pdf=True)

            paths = {
                "html_path": str(saved["html"]) if "html" in saved else None,
                "pdf_path": str(saved["pdf"]) if "pdf" in saved else None,
            }

            return SkillResult(
                status=SkillStatus.SUCCESS,
                data={
                    "paths": paths,
                    "snapshot_path": str(snap_path),
                    "report_type": "cf_wpe_performance",
                    "target": target,
                    "has_previous": has_previous,
                },
                message=f"CF & WPE performance report saved: {paths.get('html_path', 'unknown')}",
            )
        except Exception as e:
            log.error("Infra report failed: %s", e)
            return SkillResult(
                status=SkillStatus.FAILURE,
                message=f"Infrastructure report generation failed: {e}",
                errors=[str(e)],
            )

    async def _collect_data(self, target: str) -> dict:
        """Pull live data from CF, WPE, and MainWP APIs."""
        from core.config import ToolkitConfig
        from skills.cloudflare.client import get_cf_client
        from skills.cloudflare._resolve import resolve_targets
        from skills.cloudflare.o2o_verify import O2OVerifySkill
        from skills.wpengine.cpu_monitor import CPUMonitorSkill

        config = ToolkitConfig()
        accounts = config.get_all_accounts()
        collection_errors = []

        # ---- Monday.com site status filter ----
        site_statuses = await self._fetch_monday_statuses()
        status_counts = {"active": 0, "cancelling": 0, "cancelled": 0, "not_found": 0}

        all_sites = config.get_active_sites()
        active_sites = []
        for site in all_sites:
            domain = site.get("domain", "")
            status = site_statuses.get(domain.lower(), "not_found")
            status_counts[status] = status_counts.get(status, 0) + 1
            if status not in ("cancelled",):
                active_sites.append(site)

        log.info(
            "Monday filter: %d active, %d cancelling, %d cancelled, %d not found (of %d total)",
            status_counts["active"], status_counts["cancelling"],
            status_counts["cancelled"], status_counts["not_found"], len(all_sites),
        )
        # Use active_sites for CF zone resolution instead of all sites
        active_domains = {s["domain"] for s in active_sites if s.get("domain")}

        # ---- WPE data by account ----
        cpu_skill = CPUMonitorSkill()
        wpe_by_account = {}
        all_alerts = []
        all_top_db = []
        totals = {"total_installs": 0, "avg_req_per_visit": 0, "total_php_fatals": 0, "warning_sites": 0, "critical_sites": 0}

        for acct_name in accounts:
            result = await cpu_skill.run(target=acct_name)
            if result.status == SkillStatus.FAILURE:
                collection_errors.append({"domain": acct_name, "error": result.message})
                continue

            envs = result.data.get("environments", [])
            flagged_names = result.data.get("flagged", [])  # list of env name strings

            # Build lookup of env data by name
            env_lookup = {e["name"]: e for e in envs if isinstance(e, dict)}

            # Extract req/visit ratios (field is req_visit_ratio, may be None)
            rpv_values = [e.get("req_visit_ratio") or 0 for e in envs if isinstance(e, dict)]
            avg_rpv = round(sum(rpv_values) / max(len(rpv_values), 1), 1)

            # Count warnings vs criticals from env flags
            warning_count = 0
            critical_count = 0
            for env in envs:
                if not isinstance(env, dict):
                    continue
                for flag in env.get("flags", []):
                    if flag.startswith("CRITICAL"):
                        critical_count += 1
                        break
                    elif flag.startswith("WARNING"):
                        warning_count += 1
                        break

            # Aggregate DB and autoload metrics
            db_sizes = [e.get("storage_database_bytes", 0) for e in envs if isinstance(e, dict)]
            autoloads = [e.get("autoloaded_bytes", 0) for e in envs if isinstance(e, dict)]
            avg_db_mb = round(sum(db_sizes) / max(len(db_sizes), 1) / 1048576, 1)
            max_db_mb = round(max(db_sizes, default=0) / 1048576, 1)
            avg_autoload_kb = round(sum(autoloads) / max(len(autoloads), 1) / 1024, 1)

            # Collect top DB sites for this account
            for env in envs:
                if not isinstance(env, dict):
                    continue
                db_mb = round(env.get("storage_database_bytes", 0) / 1048576, 1)
                if db_mb > 100:  # Only show sites > 100MB
                    all_top_db.append({
                        "name": env["name"],
                        "account": acct_name,
                        "db_mb": db_mb,
                        "tables": env.get("database_tables_count", 0),
                        "autoload_kb": round(env.get("autoloaded_bytes", 0) / 1024, 1),
                    })

            acct_data = {
                "total_installs": len(envs),
                "avg_db_mb": avg_db_mb,
                "max_db_mb": max_db_mb,
                "avg_autoload_kb": avg_autoload_kb,
                "cpu_usage": {
                    "avg_req_per_visit": avg_rpv,
                    "warning_count": warning_count,
                    "critical_count": critical_count,
                },
            }
            wpe_by_account[acct_name] = acct_data
            totals["total_installs"] += len(envs)
            totals["warning_sites"] += warning_count
            totals["critical_sites"] += critical_count

            # Build alerts from flagged env names with actual flag reasons
            for name in flagged_names:
                env_data = env_lookup.get(name, {})
                flags = env_data.get("flags", [])
                reason = flags[0] if flags else "Flagged by WP Engine"
                all_alerts.append({
                    "install": name,
                    "account": acct_name,
                    "reason": reason,
                })

        if wpe_by_account:
            all_rpv = [a["cpu_usage"]["avg_req_per_visit"] for a in wpe_by_account.values()]
            totals["avg_req_per_visit"] = round(sum(all_rpv) / len(all_rpv), 1)

        # ---- PHP error check on flagged + top DB sites (SSH) ----
        php_errors = await self._check_php_errors(all_alerts, all_top_db[:5])

        # Sort top DB sites by size descending, take top 10
        all_top_db.sort(key=lambda x: x["db_mb"], reverse=True)

        # ---- CF O2O compliance data ----
        cf_client = get_cf_client()
        all_zones = await resolve_targets(target, cf_client)
        # Filter to only active/cancelling domains from Monday
        zones = [z for z in all_zones if z["domain"] in active_domains] if active_domains else all_zones
        log.info("CF zones after Monday filter: %d (of %d resolved)", len(zones), len(all_zones))
        o2o_skill = O2OVerifySkill()

        o2o_compliant = 0
        o2o_non_compliant = 0
        cf_by_account = {}
        top_issues = []
        check_failure_counts = {}

        for zone in zones:
            domain = zone["domain"]
            site_config = config.get_site(domain)
            acct_name = site_config.get("wpe_account", "unknown") if site_config else "unknown"

            o2o_result = await o2o_skill.run(target=domain)
            if o2o_result.status == SkillStatus.FAILURE:
                collection_errors.append({"domain": domain, "error": o2o_result.message})
                continue

            checks = o2o_result.data.get("checks", [])
            passed = o2o_result.data.get("passed", 0)
            total_checks = o2o_result.data.get("total", 0)
            is_compliant = passed == total_checks

            if is_compliant:
                o2o_compliant += 1
            else:
                o2o_non_compliant += 1
                failures = [c["name"] for c in checks if not c["passed"]]
                if failures:
                    top_issues.append({"domain": domain, "failures": failures})
                for f in failures:
                    check_failure_counts[f] = check_failure_counts.get(f, 0) + 1

            if acct_name not in cf_by_account:
                cf_by_account[acct_name] = {"total_zones": 0, "compliant": 0, "non_compliant": 0}
            cf_by_account[acct_name]["total_zones"] += 1
            if is_compliant:
                cf_by_account[acct_name]["compliant"] += 1
            else:
                cf_by_account[acct_name]["non_compliant"] += 1

        for acct_name, acct in cf_by_account.items():
            tz = acct["total_zones"]
            acct["compliance_pct"] = round(acct["compliant"] / tz * 100, 1) if tz > 0 else 0

        total_zones = o2o_compliant + o2o_non_compliant
        compliance_pct = round(o2o_compliant / total_zones * 100, 1) if total_zones > 0 else 0

        # Human-readable check names
        top_failing_checks = sorted(
            [{"name": k, "label": CHECK_LABELS.get(k, k), "count": v}
             for k, v in check_failure_counts.items()],
            key=lambda x: x["count"], reverse=True,
        )[:10]

        # ---- MainWP plugin updates ----
        mainwp_data = await self._fetch_mainwp_updates()

        # ---- CF analytics (sample zones) ----
        cf_analytics = await self._fetch_cf_analytics(zones)

        # ---- O2O baseline comparison ----
        o2o_baseline = self._load_o2o_baseline()

        return {
            "site_status": status_counts,
            "mainwp": mainwp_data,
            "wpe": {
                "by_account": wpe_by_account,
                "totals": totals,
                "alerts": all_alerts,
                "top_db_sites": all_top_db[:10],
                "php_errors": php_errors,
            },
            "cloudflare": {
                "total_zones": total_zones,
                "o2o_compliant": o2o_compliant,
                "o2o_non_compliant": o2o_non_compliant,
                "compliance_pct": compliance_pct,
                "by_account": cf_by_account,
                "top_issues": top_issues[:10],
                "top_failing_checks": top_failing_checks,
            },
            "cf_analytics": cf_analytics,
            "o2o_baseline": o2o_baseline,
            "collection_errors": collection_errors,
        }

    async def _fetch_cf_analytics(self, zones: list[dict]) -> dict:
        """Sample zones for cache/traffic analytics. Returns fleet-wide aggregates."""
        import random
        from skills.cloudflare.client import get_cf_client

        QUERY = '''
        {
          viewer {
            zones(filter: {zoneTag: "%s"}) {
              httpRequests1dGroups(filter: {date_geq: "%s", date_leq: "%s"}, limit: 7) {
                sum { requests cachedRequests threats pageViews }
              }
            }
          }
        }
        '''

        client = get_cf_client()
        today = datetime.now().strftime("%Y-%m-%d")
        week_ago = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")

        # Sample up to 30 zones
        sample = random.sample(zones, min(30, len(zones))) if len(zones) > 30 else zones

        total_requests = 0
        total_cached = 0
        total_threats = 0
        sampled = 0

        for zone in sample:
            try:
                result = await client.graphql(QUERY % (zone["zone_id"], week_ago, today))
                groups = result.get("data", {}).get("viewer", {}).get("zones", [{}])[0].get("httpRequests1dGroups", [])
                for g in groups:
                    total_requests += g["sum"]["requests"]
                    total_cached += g["sum"]["cachedRequests"]
                    total_threats += g["sum"]["threats"]
                sampled += 1
            except Exception as e:
                log.debug("Analytics failed for %s: %s", zone["domain"], e)

        cache_hit_rate = round(total_cached / max(total_requests, 1) * 100, 1)

        # Extrapolate to fleet
        scale = len(zones) / max(sampled, 1)

        return {
            "sampled_zones": sampled,
            "total_zones": len(zones),
            "cache_hit_rate": cache_hit_rate,
            "total_requests_7d": total_requests,
            "total_cached_7d": total_cached,
            "total_threats_7d": total_threats,
            "est_fleet_requests_7d": int(total_requests * scale),
            "est_fleet_cached_7d": int(total_cached * scale),
            "est_fleet_threats_7d": int(total_threats * scale),
        }

    def _load_o2o_baseline(self) -> dict:
        """Load previous O2O compliance audit for comparison."""
        import json, glob
        from pathlib import Path

        pattern = "data/reports/o2o-compliance-*.json"
        files = sorted(glob.glob(pattern), reverse=True)
        if not files:
            return {}

        try:
            data = json.loads(Path(files[0]).read_text(encoding="utf-8"))
            return {
                "date": data.get("date", "unknown"),
                "zones_audited": data.get("zones_audited", 0),
                "compliant": data.get("compliant", 0),
                "non_compliant": data.get("non_compliant", 0),
                "failure_counts": data.get("failure_counts", {}),
            }
        except Exception as e:
            log.warning("Failed to load O2O baseline: %s", e)
            return {}

    async def _fetch_monday_statuses(self) -> dict[str, str]:
        """Read site statuses from cached Monday.com JSON file.

        The cache file at data/monday-status-cache.json is populated externally
        via MCP tools before running the report. Returns {domain: normalized_status}.
        Degrades gracefully if the cache is missing or stale (>7 days).
        """
        import json
        from pathlib import Path
        from datetime import datetime, timedelta

        CACHE_PATH = Path("data/monday-status-cache.json")

        STATUS_MAPPING = {
            # active
            "Active": "active",
            "Implementation": "active",
            "Live - In Redesign": "active",
            "Change Freeze": "active",
            "PPC only Live": "active",
            "Other Services": "active",
            # cancelling
            "Notified to Cancel": "cancelling",
            "Stop Work": "cancelling",
            "Site Lock": "cancelling",
            "Collections/Site Lock": "cancelling",
            "Stalled": "cancelling",
            # cancelled
            "Cancelled": "cancelled",
            "Terminated": "cancelled",
            "Did Not Launch": "cancelled",
        }

        if not CACHE_PATH.exists():
            log.warning("Monday cache not found at %s — skipping site status filter", CACHE_PATH)
            return {}

        try:
            cache_data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            log.warning("Failed to read Monday cache: %s", e)
            return {}

        # Check staleness
        updated_str = cache_data.get("updated", "")
        try:
            updated_date = datetime.strptime(updated_str, "%Y-%m-%d")
            if datetime.now() - updated_date > timedelta(days=7):
                log.warning("Monday cache is stale (updated %s) — skipping site status filter", updated_str)
                return {}
        except ValueError:
            log.warning("Monday cache has invalid date '%s' — skipping site status filter", updated_str)
            return {}

        raw_statuses = cache_data.get("statuses", {})
        statuses = {}
        for domain, raw_status in raw_statuses.items():
            statuses[domain.lower()] = STATUS_MAPPING.get(raw_status, "active")

        log.info("Monday cache: loaded %d site statuses (updated %s)", len(statuses), updated_str)
        return statuses

    async def _check_php_errors(self, alerts: list[dict], top_db_sites: list[dict]) -> list[dict]:
        """Check PHP errors on flagged and top DB sites via SSH. Returns list of site error summaries."""
        from skills.wpengine.ssh import WPESSHClient
        from skills.wpengine.site_health import _parse_php_errors

        # Build unique list of installs to check
        installs_to_check = {}
        for alert in alerts:
            name = alert["install"]
            if name not in installs_to_check:
                installs_to_check[name] = alert["account"]
        for site in top_db_sites:
            name = site["name"]
            if name not in installs_to_check:
                installs_to_check[name] = site["account"]

        results = []
        for install_name, account in installs_to_check.items():
            try:
                ssh = WPESSHClient(install_name=install_name)
                log_text = await ssh.tail_log(
                    f"~/sites/{install_name}/wp-content/debug.log", lines=200,
                )
                fatal_count, error_count = _parse_php_errors(log_text)
                if fatal_count > 0 or error_count > 0:
                    results.append({
                        "install": install_name,
                        "account": account,
                        "fatals": fatal_count,
                        "errors": error_count,
                    })
                    log.info("PHP errors on %s: %d fatals, %d total", install_name, fatal_count, error_count)
            except Exception as e:
                log.debug("PHP error check skipped for %s: %s", install_name, e)

        return results

    async def _fetch_mainwp_updates(self) -> dict:
        """Fetch pending updates from MainWP REST API. Degrades gracefully."""
        import os
        import httpx
        from core.config import ToolkitConfig

        ToolkitConfig()
        mainwp_url = os.environ.get("MAINWP_URL", "")
        api_key = os.environ.get("MAINWP_API_KEY", "")

        if not mainwp_url or not api_key:
            log.warning("MainWP not configured — skipping plugin updates")
            return {}

        headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}

        try:
            async with httpx.AsyncClient(timeout=30) as client:
                # Get total managed sites
                r_sites = await client.get(f"{mainwp_url}/wp-json/mainwp/v2/sites", headers=headers)
                total_managed = r_sites.json().get("total", 0) if r_sites.status_code == 200 else 0

                r = await client.get(f"{mainwp_url}/wp-json/mainwp/v2/updates", headers=headers)
                if r.status_code != 200:
                    log.warning("MainWP updates API returned %d", r.status_code)
                    return {}
                updates = r.json().get("data", [])

            # Aggregate
            by_type = {"core": 0, "plugin": 0, "theme": 0}
            sites_needing = set()
            plugin_counts = {}
            site_counts = {}

            for u in updates:
                t = u.get("type", "plugin")
                by_type[t] = by_type.get(t, 0) + 1
                site_name = u.get("site_name", "?")
                sites_needing.add(site_name)
                site_counts[site_name] = site_counts.get(site_name, 0) + 1
                if t == "plugin":
                    name = u.get("name", "?")
                    plugin_counts[name] = plugin_counts.get(name, 0) + 1

            top_plugins = sorted(
                [{"name": k, "count": v} for k, v in plugin_counts.items()],
                key=lambda x: x["count"], reverse=True,
            )[:10]

            top_sites = sorted(
                [{"name": k, "count": v} for k, v in site_counts.items()],
                key=lambda x: x["count"], reverse=True,
            )[:10]

            log.info("MainWP: %d pending updates across %d sites", len(updates), len(sites_needing))

            sites_up_to_date = max(0, total_managed - len(sites_needing))
            up_to_date_pct = round(sites_up_to_date / max(total_managed, 1) * 100, 0)

            return {
                "total_managed": total_managed,
                "total_updates": len(updates),
                "sites_needing_updates": len(sites_needing),
                "sites_up_to_date": sites_up_to_date,
                "up_to_date_pct": int(up_to_date_pct),
                "by_type": by_type,
                "top_plugins": top_plugins,
                "top_sites": top_sites,
            }

        except Exception as e:
            log.warning("MainWP fetch failed: %s", e)
            return {}

    def _build_executive_summary(
        self, site_status: dict, cf: dict, wpe: dict, accounts_below_50: int,
        mainwp: dict | None = None, cf_analytics: dict | None = None,
    ) -> str:
        """Generate a plain-English executive summary from the data."""
        active = site_status.get("active", 0) + site_status.get("cancelling", 0)
        total_zones = cf.get("total_zones", 0)
        compliant = cf.get("o2o_compliant", 0)
        pct = cf.get("compliance_pct", 0)
        alerts = len(wpe.get("alerts", []))

        lines = []

        # Portfolio size
        if active:
            lines.append(f"The fleet manages {active} active sites across multiple WP Engine accounts.")
        else:
            lines.append(f"This report covers {total_zones} Cloudflare zones across multiple WP Engine accounts.")

        # Compliance headline
        if pct >= 80:
            lines.append(f"O2O compliance is strong at {pct}% ({compliant} of {total_zones} zones fully compliant).")
        elif pct >= 50:
            lines.append(f"O2O compliance is at {pct}% ({compliant} of {total_zones} zones). Improvement needed to reach the 80% target.")
        else:
            lines.append(f"O2O compliance requires attention at {pct}% ({compliant} of {total_zones} zones). Over half of active zones have configuration gaps.")

        # Worst accounts
        if accounts_below_50 > 0:
            lines.append(f"{accounts_below_50} of multiple accounts are below 50% compliance and should be prioritized for remediation.")

        # Top issue
        checks = cf.get("top_failing_checks", [])
        if checks:
            top = checks[0]
            lines.append(f"The most common issue is \"{top['label']}\" affecting {top['count']} sites.")

        # WPE server health
        top_db = wpe.get("top_db_sites", [])
        if top_db:
            biggest = top_db[0]
            lines.append(f"On the server side, {len(top_db)} sites have databases over 100 MB (largest: {biggest['name']} at {biggest['db_mb']} MB).")
        if alerts:
            lines.append(f"{alerts} site(s) flagged by WP Engine for exceeding resource thresholds.")

        # CF analytics
        if cf_analytics and cf_analytics.get("sampled_zones", 0) > 0:
            cache_rate = cf_analytics.get("cache_hit_rate", 0)
            est_requests = cf_analytics.get("est_fleet_requests_7d", 0)
            est_threats = cf_analytics.get("est_fleet_threats_7d", 0)
            lines.append(f"Cloudflare fleet-wide cache hit rate averaging {cache_rate}%.")
            lines.append(f"Over {est_requests:,} requests served from Cloudflare edge this week.")
            lines.append(f"{est_threats:,} threats blocked.")

        # MainWP updates
        if mainwp and mainwp.get("total_managed", 0) > 0:
            pct = mainwp.get("up_to_date_pct", 0)
            managed = mainwp.get("total_managed", 0)
            pending = mainwp.get("total_updates", 0)
            if pending > 0:
                lines.append(
                    f"{managed} sites managed in MainWP with {pct}% fully up to date. "
                    f"{pending} updates pending across {mainwp['sites_needing_updates']} sites."
                )
            else:
                lines.append(f"All {managed} sites managed in MainWP are fully up to date.")

        return " ".join(lines)

    def _build_action_items(self, data: dict) -> list[dict]:
        """Generate prioritized action items from collected data."""
        items = []
        cf = data.get("cloudflare", {})

        # P1: Accounts below 50% compliance (sorted worst first)
        for acct_name, acct in sorted(
            cf.get("by_account", {}).items(),
            key=lambda x: x[1].get("compliance_pct", 0),
        ):
            pct = acct.get("compliance_pct", 100)
            non_compliant = acct.get("non_compliant", 0)
            if pct < 50:
                items.append({
                    "priority": "P1",
                    "text": f"Remediate {acct_name} \u2014 {pct}% compliant ({non_compliant} zones need fixes)",
                })

        # P2: Top 3 most common failing checks (fleet-wide action)
        for check in cf.get("top_failing_checks", [])[:3]:
            label = check.get("label", check["name"])
            items.append({
                "priority": "P2",
                "text": f"Fix \"{label}\" across {check['count']} sites",
            })

        # P2: Top 3 largest databases (> 500MB)
        db_count = 0
        for site in data.get("wpe", {}).get("top_db_sites", []):
            if site["db_mb"] > 500 and db_count < 3:
                items.append({
                    "priority": "P2",
                    "text": f"Optimize database for {site['name']} ({site['account']}) \u2014 {site['db_mb']} MB",
                })
                db_count += 1

        # P3: WPE infrastructure alerts
        for alert in data.get("wpe", {}).get("alerts", []):
            items.append({
                "priority": "P3",
                "text": f"Review {alert['install']} ({alert['account']}) \u2014 {alert['reason']}",
            })

        return items

    def _register_filters(self, renderer: ReportRenderer) -> None:
        """Register custom Jinja2 filters for delta formatting."""

        def _safe_get(obj, default=None):
            if obj is None or obj == "":
                return default
            return obj

        def delta_fmt(delta_obj):
            d = _safe_get(delta_obj)
            if d is None or not isinstance(d, dict):
                return ""
            val = d.get("value", 0)
            direction = d.get("direction", "flat")
            arrow = "\u2191" if direction == "up" else "\u2193" if direction == "down" else "\u2194"
            return f"{arrow} {abs(val)}"

        def delta_fmt_pct(delta_obj):
            d = _safe_get(delta_obj)
            if d is None or not isinstance(d, dict):
                return ""
            val = d.get("value", 0)
            direction = d.get("direction", "flat")
            arrow = "\u2191" if direction == "up" else "\u2193" if direction == "down" else "\u2194"
            return f"{arrow} {abs(round(val, 1))}%"

        def delta_class(delta_obj, semantic="neutral"):
            d = _safe_get(delta_obj)
            if d is None or not isinstance(d, dict):
                return "neutral"
            direction = d.get("direction", "flat")
            if direction == "flat":
                return "delta-flat"
            if semantic == "positive":
                return f"delta-{direction} positive" if direction == "up" else f"delta-{direction}"
            elif semantic == "negative":
                return f"delta-{direction}" if direction == "up" else f"delta-{direction} positive"
            return f"delta-{direction}"

        def format_number(value):
            try:
                return f"{int(value):,}"
            except (ValueError, TypeError):
                return str(value)

        renderer.env.filters["delta_fmt"] = delta_fmt
        renderer.env.filters["delta_fmt_pct"] = delta_fmt_pct
        renderer.env.filters["delta_class"] = delta_class
        renderer.env.filters["format_number"] = format_number
