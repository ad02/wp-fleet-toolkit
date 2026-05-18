# skills/reporting/snapshot.py
"""Save, load, and compare infrastructure performance snapshots."""

import json
from pathlib import Path

_DEFAULT_DIR = Path("data/snapshots")


class SnapshotManager:
    """Manages dated JSON snapshots for month-over-month comparison."""

    def __init__(self, snapshot_dir: str | Path = _DEFAULT_DIR) -> None:
        self.snapshot_dir = Path(snapshot_dir)

    def save(self, data: dict) -> Path:
        """Save snapshot as YYYY-MM-DD.json. Overwrites if same day."""
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        date_str = data["date"]
        path = self.snapshot_dir / f"{date_str}.json"
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return path

    def load_previous(self, before_date: str) -> dict | None:
        """Find and load most recent snapshot before given date. Returns None if none found."""
        if not self.snapshot_dir.exists():
            return None
        candidates = sorted(
            [f for f in self.snapshot_dir.glob("*.json") if f.stem < before_date],
            reverse=True,
        )
        if not candidates:
            return None
        return json.loads(candidates[0].read_text(encoding="utf-8"))

    def compute_deltas(self, current: dict, previous: dict | None) -> dict:
        """Compare two snapshots. Returns nested dict with direction/value for each metric."""
        if not previous:
            return {}
        return {
            "wpe": self._diff_section(current.get("wpe", {}), previous.get("wpe", {})),
            "cloudflare": self._diff_section(current.get("cloudflare", {}), previous.get("cloudflare", {})),
        }

    def _diff_section(self, cur: dict, prev: dict) -> dict:
        """Recursively diff two dicts, producing {value, direction} for numeric leaves."""
        result = {}
        for key in cur:
            if key not in prev:
                continue
            cv, pv = cur[key], prev[key]
            if isinstance(cv, dict) and isinstance(pv, dict):
                sub = self._diff_section(cv, pv)
                if sub:
                    result[key] = sub
            elif isinstance(cv, (int, float)) and isinstance(pv, (int, float)):
                diff = cv - pv
                result[key] = {
                    "value": diff,
                    "direction": "up" if diff > 0 else "down" if diff < 0 else "flat",
                }
        return result
