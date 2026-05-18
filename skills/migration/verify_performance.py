"""
migration.verify_performance — Core Web Vitals check via PageSpeed Insights.

Measures LCP, CLS, INP, FCP, TTFB for key routes on a deployed PHP→CF conversion.
Uses Google PageSpeed Insights v5 (no API key required for low volume).
Returns pass/warn/fail against the pipeline v2 targets from
Pipeline-v2-Gotchas-Bible.md Global Requirements:
    LCP < 2.5s, CLS < 0.1, INP < 200ms.

CrUX field data is attached when available; lab (Lighthouse) is used as fallback.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import httpx

from skills.base import BaseSkill, SkillResult, SkillStatus
from core.logger import get_logger

log = get_logger("migration.verify_performance")

PSI_ENDPOINT = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"

# Pipeline v2 targets
TARGETS = {
    "LCP": {"good": 2500, "needs_improvement": 4000},  # ms
    "CLS": {"good": 0.1, "needs_improvement": 0.25},
    "INP": {"good": 200, "needs_improvement": 500},    # ms
    "FCP": {"good": 1800, "needs_improvement": 3000},  # ms
    "TTFB": {"good": 800, "needs_improvement": 1800},  # ms
}

DEFAULT_ROUTES = ["/", "/breast-augmentation-houston", "/contact-us", "/blog"]


@dataclass
class RouteMetrics:
    path: str
    strategy: str  # "mobile" | "desktop"
    source: str  # "field" | "lab" | "none"
    lcp_ms: float | None = None
    cls: float | None = None
    inp_ms: float | None = None
    fcp_ms: float | None = None
    ttfb_ms: float | None = None
    perf_score: float | None = None
    error: str = ""
    verdict: dict[str, str] = field(default_factory=dict)


class VerifyPerformanceSkill(BaseSkill):
    name = "migration.verify_performance"
    description = (
        "Core Web Vitals check via PageSpeed Insights v5. Measures LCP, CLS, INP, FCP, TTFB "
        "on key routes. Returns pass/warn/fail against pipeline v2 targets (LCP<2.5s, CLS<0.1, INP<200ms)."
    )
    version = "1.0.0"
    required_inputs = ["target"]
    optional_inputs = ["routes", "strategy", "api_key"]

    async def run(self, **kwargs) -> SkillResult:
        await self.validate_inputs(**kwargs)
        target = kwargs["target"].rstrip("/")
        routes = kwargs.get("routes") or DEFAULT_ROUTES
        strategy = kwargs.get("strategy", "mobile")
        api_key = kwargs.get("api_key")  # optional; PSI tolerates anonymous at low volume

        results: list[RouteMetrics] = []
        async with httpx.AsyncClient(timeout=60.0) as client:
            for path in routes:
                results.append(await self._psi_one(client, target, path, strategy, api_key))

        # Roll up severity
        failing_metrics: list[str] = []
        warning_metrics: list[str] = []
        errored_routes: list[str] = []
        measured_routes = 0
        for r in results:
            if r.error:
                errored_routes.append(f"{r.path}: {r.error[:80]}")
                continue
            if r.verdict:
                measured_routes += 1
            for metric, verdict in r.verdict.items():
                label = f"{r.path} [{metric}]"
                if verdict == "fail":
                    failing_metrics.append(label)
                elif verdict == "warn":
                    warning_metrics.append(label)

        if errored_routes and measured_routes == 0:
            status = SkillStatus.WARNING
            message = f"Performance check could not complete — {len(errored_routes)} route(s) errored. See per-route errors."
        elif failing_metrics:
            status = SkillStatus.FAILURE
            message = f"{len(failing_metrics)} metric(s) failing CWV targets across {measured_routes} measured route(s)."
        elif warning_metrics:
            status = SkillStatus.WARNING
            message = f"{len(warning_metrics)} metric(s) in 'needs improvement' band across {measured_routes} measured route(s)."
        elif measured_routes > 0:
            status = SkillStatus.SUCCESS
            message = f"All {measured_routes} measured route(s) meet CWV targets."
        else:
            status = SkillStatus.WARNING
            message = "No measurable data returned — check per-route errors."

        return SkillResult(
            status=status,
            message=message,
            data={
                "target": target,
                "strategy": strategy,
                "routes": [r.__dict__ for r in results],
                "summary": {
                    "failing": failing_metrics,
                    "warning": warning_metrics,
                    "targets": TARGETS,
                },
            },
            errors=failing_metrics,
        )

    async def _psi_one(
        self, client: httpx.AsyncClient, target: str, path: str,
        strategy: str, api_key: str | None,
    ) -> RouteMetrics:
        url = f"{target}{path}"
        metrics = RouteMetrics(path=path, strategy=strategy, source="none")

        params = {"url": url, "strategy": strategy, "category": "performance"}
        if api_key:
            params["key"] = api_key

        try:
            r = await client.get(PSI_ENDPOINT, params=params)
            if r.status_code == 429:
                metrics.error = (
                    "PSI quota exceeded (anonymous daily limit is ~25 queries/IP). "
                    "Provide api_key input for higher quota (free tier: 25k/day). "
                    "Get a key at https://developers.google.com/speed/docs/insights/v5/get-started"
                )
                return metrics
            if r.status_code != 200:
                metrics.error = f"PSI returned {r.status_code}: {r.text[:150]}"
                return metrics
            data = r.json()
        except Exception as e:
            metrics.error = f"PSI request failed: {e}"
            return metrics

        # Try CrUX field data first (real-user metrics from 28-day window)
        loading_exp = data.get("loadingExperience", {}) or data.get("originLoadingExperience", {})
        metrics_data = loading_exp.get("metrics", {}) or {}
        if metrics_data:
            metrics.source = "field"
            metrics.lcp_ms = self._percentile(metrics_data.get("LARGEST_CONTENTFUL_PAINT_MS"))
            metrics.cls = self._percentile(metrics_data.get("CUMULATIVE_LAYOUT_SHIFT_SCORE"), divisor=100)
            metrics.inp_ms = self._percentile(metrics_data.get("INTERACTION_TO_NEXT_PAINT"))
            metrics.fcp_ms = self._percentile(metrics_data.get("FIRST_CONTENTFUL_PAINT_MS"))
            metrics.ttfb_ms = self._percentile(metrics_data.get("EXPERIMENTAL_TIME_TO_FIRST_BYTE"))

        # Fallback to lab metrics (single run, less stable)
        lh = data.get("lighthouseResult", {})
        audits = lh.get("audits", {}) or {}
        if metrics.source == "none":
            metrics.source = "lab"
            metrics.lcp_ms = (audits.get("largest-contentful-paint") or {}).get("numericValue")
            metrics.cls = (audits.get("cumulative-layout-shift") or {}).get("numericValue")
            metrics.fcp_ms = (audits.get("first-contentful-paint") or {}).get("numericValue")
            metrics.ttfb_ms = (audits.get("server-response-time") or {}).get("numericValue")
            # INP isn't in lab; only in field data
        # Perf score is always lab
        categories = lh.get("categories", {})
        perf = (categories.get("performance") or {}).get("score")
        if perf is not None:
            metrics.perf_score = perf * 100

        # Verdict per metric
        for name, value in (
            ("LCP", metrics.lcp_ms), ("CLS", metrics.cls), ("INP", metrics.inp_ms),
            ("FCP", metrics.fcp_ms), ("TTFB", metrics.ttfb_ms),
        ):
            if value is None:
                continue
            t = TARGETS[name]
            if value <= t["good"]:
                metrics.verdict[name] = "pass"
            elif value <= t["needs_improvement"]:
                metrics.verdict[name] = "warn"
            else:
                metrics.verdict[name] = "fail"
        return metrics

    @staticmethod
    def _percentile(field: dict | None, divisor: float = 1.0) -> float | None:
        if not field:
            return None
        p75 = field.get("percentile")
        if p75 is None:
            return None
        return float(p75) / divisor
