# Validator Allowlist — O2O Pipeline Integration

**Status:** plan (implementation pending)
**Depends on:** `skills/cloudflare/push_validator_allowlist.py` (shipped 2026-04-14)
**Related:** `data/standards/cf-config.yml` (waf_validator_allowlist standard)

## Why

The validator + crawler allowlist Skip rule lets Schema.org validator, Google Rich Results Test, PageSpeed, Lighthouse, and social-media previewers past the country challenge without bypassing managed WAF. Shipped and tested on `client-v.example.com` 2026-04-14.

For new O2O setup and fleet backfill, this rule should be applied as part of the standard configuration — not as a reactive fix when a client reports "my schema won't validate."

## Integration points

### 1. New O2O setup (per-site)
Where: `scripts/o2o_lib/configure.py` (Phase 2 of the O2O Lite Completion Pipeline)

After the country challenge rule is pushed, call the validator allowlist skill:

```python
from skills.cloudflare.push_validator_allowlist import PushValidatorAllowlistSkill

async def push_validator_allowlist(domain: str) -> dict:
    skill = PushValidatorAllowlistSkill()
    result = await skill.run(target=domain, mode="apply", verify=True)
    return {"status": result.status.value, "data": result.data}
```

Must run AFTER the country challenge rule is created, otherwise there's no rule to position before — the skill handles empty rulesets gracefully but order is only guaranteed if the country challenge already exists.

### 2. Fleet backfill (one-time)
Where: new one-off run of `scripts/cf_push_validator_allowlist_batch.py`

Input: list of active O2O zones (reuse the same zone list that `cloudflare.audit_config` walks).

```bash
# Generate the input list
python -c "
import json
from pathlib import Path
data = json.loads(Path('data/reports/monday-found-in-wpe.json').read_text())
active = [d for d, s in data.items() if s == 'Active']
Path('data/reports/active-o2o-zones.txt').write_text('\n'.join(active))
"

# Dry run first
python scripts/cf_push_validator_allowlist_batch.py data/reports/active-o2o-zones.txt

# Apply in batches
python scripts/cf_push_validator_allowlist_batch.py data/reports/active-o2o-zones.txt --apply --concurrency 4
```

### 3. Compliance audit (continuous)
Already wired: `skills/cloudflare/check_waf.py` now flags missing or mis-ordered validator allowlist as a WARNING issue. No action required — running `fleet run cloudflare.check_waf --target <domain>` will surface drift.

### 4. O2O standard (enforced)
Already wired: `data/standards/cf-config.yml` declares `waf_validator_allowlist_required: true` under `o2o_full`, with the full rule definition under `waf_validator_allowlist`. Future O2O audit skills should reference this.

## Rollout plan

- [ ] **Phase 1 — pilot (done 2026-04-14):** `client-v.example.com` — verified, all tests pass.
- [ ] **Phase 2 — batch pilot (10 sites):** pick 10 active O2O sites, run `--apply` via batch driver, audit with `check_waf`.
- [ ] **Phase 3 — fleet backfill (~265 active O2O sites):** run batch driver at `--concurrency 4` with per-call verify. Review summary report for anomalies.
- [ ] **Phase 4 — integrate into new O2O setup:** wire `PushValidatorAllowlistSkill` into `scripts/o2o_lib/configure.py` so every new site gets the rule by default.
- [ ] **Phase 5 — retire the one-off script:** delete `scripts/cf_add_validator_allowlist.py` once batch driver + skill are in production use.

## Risks / mitigations

| Risk | Mitigation |
|------|-----------|
| Ruleset API quota during fleet-wide push | Batch driver caps concurrency at 4; CF client has 429 retry |
| Rule inserted in wrong position (after challenge) | Skill uses `position: before <first_rule_id>`; `check_waf` flags mis-order |
| Client zone has no existing rules | Skill drops `position` when ruleset empty and appends — fine because there's no challenge rule ahead to bypass |
| Client zone has managed WAF disabled | Allowlist is harmless there; no regression |
| UA spoofing bypasses country challenge | Accepted — narrow skip only covers country challenge + SBFM, not managed WAF |
