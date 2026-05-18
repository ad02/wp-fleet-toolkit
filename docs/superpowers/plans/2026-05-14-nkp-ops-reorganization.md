# Fleet-Ops Workspace Reorganization Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` for inline execution with checkpoints, or `superpowers:subagent-driven-development` for fresh-subagent-per-task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Sort the wp-fleet-toolkit workspace into clean buckets — **skills** (atomic capabilities), **pipelines** (orchestrated workflows), **projects** (long-running initiatives with state) — without losing any file or breaking imports.

**Architecture:** Single feature branch (`chore/reorg-2026-05-14`). Each phase commits independently so it's bisectable. All "deletions" are MOVE-TO-ATTIC (`data/_attic/2026-05-14-reorg/` for non-MD, `docs/_attic/` for any displaced .md) so nothing is lost. Tracked files move with `git mv` to preserve history; untracked files move with PowerShell `Move-Item`.

**Tech Stack:** PowerShell 5.1, Git, pytest (Python 3.11+).

**Constraints (user mandate, non-negotiable):**
- **No `.md` files deleted, ever.** Any displaced `.md` → `docs/_attic/`.
- **No important files deleted, ever.** Anything ambiguous → `data/_attic/2026-05-14-reorg/<original-path>`.
- WIP on `feat/divi-gform-scanner` (11 modified files) is **not** touched. Operator must stash or commit before starting Phase 1.
- Decisions already locked: `data/clients/` → tracked; `CF-sites-repo/` → keep nested + gitignore; `node_modules/` → gitignore (visual-compare is active).

**Pre-flight (operator runs once before Phase 1):**

```powershell
# Either commit WIP on current branch:
git add -A; git commit -m "wip: pre-reorg snapshot on feat/divi-gform-scanner"
# OR stash:
git stash push -u -m "pre-reorg-2026-05-14"
```

---

## Target Structure (end state)

```
wp-fleet-toolkit/
├── CLAUDE.md                           # TRACKED (currently untracked)
├── .env / .env.example / .gitignore / pyproject.toml / package.json
│
├── core/                               # shared lib (unchanged contents)
├── agents/                             # agent framework (unchanged)
├── cli/                                # CLI entry (unchanged)
│
├── skills/                             # atomic capabilities
│   ├── bandwidth_audit/                # SKILL.md only — actual code lives in projects/bandwidth_audit/
│   ├── cloudflare/
│   ├── migration/
│   ├── monday/
│   ├── reporting/
│   ├── seo/                            # + new SKILL.md
│   ├── wordpress/
│   └── wpengine/
│
├── pipelines/                          # NEW — orchestrated multi-step workflows
│   ├── ai_search_rollout/
│   ├── cf_validator_allowlist/
│   ├── image_health/                   # artistry pilot scripts
│   └── o2o_rollout/
│
├── projects/                           # full workspaces with own state/reports
│   ├── _template/                      # unchanged
│   ├── ai-bot-blocker/                 # unchanged
│   ├── cf-image-transform/             # unchanged
│   ├── media_offload/                  # unchanged
│   ├── bandwidth_audit/                # NEW — scripts + monitoring + per-site reports
│   ├── consent_gcm/                    # NEW — scan/apply/report scripts
│   ├── wpe_consolidation/              # NEW — planner + phase scripts + decom reports
│   ├── divi_vb_investigation/          # NEW — monroe/livio HTML snapshots
│   ├── oaks_php_to_cf/                 # NEW — screenshot-* and compare-* archive
│   └── artistry_of_face/               # NEW — aof_*.html snapshots
│
├── scripts/                            # ad-hoc helpers + per-site one-offs
│   ├── _site_fixes/                    # apply_fixes_*, fix_cache_*, diagnose_*
│   └── (general utilities remain)
│
├── data/
│   ├── _attic/2026-05-14-reorg/        # NEW — anything displaced lives here for 30 days
│   ├── assets/
│   │   └── company-logo/                   # "COMPANY LOGO/" moves here
│   ├── clients/                        # TRACKED
│   ├── reports/
│   │   ├── _archive/2026-04/           # NEW — reports older than 30 days
│   │   └── (current rolling reports)
│   ├── snapshots/
│   ├── standards/
│   └── visual-compare/
│
├── docs/
│   ├── README.md                       # NEW pointer (optional, no content required)
│   ├── _attic/                         # NEW — any displaced .md lands here
│   ├── blueprint/
│   │   └── BLUEPRINT.md     # moved from root
│   ├── build-log.md
│   └── superpowers/                    # unchanged
│
├── tests/                              # unchanged
├── builds-reference/                   # untracked, ignored — unchanged
├── CF-sites-repo/                      # gitignored (kept nested)
└── node_modules/                       # gitignored
```

---

## Phase 1: Branch and Safety Net

### Task 1: Create reorg branch

**Files:** none (git state only)

- [ ] **Step 1: Verify clean working tree**

```powershell
git status --short
```

Expected: only the 231 untracked/modified files you've already seen. If anything from `feat/divi-gform-scanner` is uncommitted, run the pre-flight commands above first.

- [ ] **Step 2: Create branch off current HEAD**

```powershell
git checkout -b chore/reorg-2026-05-14
```

- [ ] **Step 3: Create attic directories**

```powershell
New-Item -ItemType Directory -Force -Path d:\wp-fleet-toolkit\data\_attic\2026-05-14-reorg | Out-Null
New-Item -ItemType Directory -Force -Path d:\wp-fleet-toolkit\docs\_attic | Out-Null
"# Attic`n`nDisplaced files preserved during 2026-05-14 reorganization. Review and remove after 30 days." | Out-File -Encoding utf8 d:\wp-fleet-toolkit\data\_attic\2026-05-14-reorg\README.md
"# Docs Attic`n`nDisplaced .md files preserved during reorganization." | Out-File -Encoding utf8 d:\wp-fleet-toolkit\docs\_attic\README.md
```

- [ ] **Step 4: Commit branch setup**

```powershell
git add data\_attic\2026-05-14-reorg\README.md docs\_attic\README.md
git commit -m "chore(reorg): create attic dirs for displaced files"
```

---

## Phase 2: Gitignore Expansion

### Task 2: Expand .gitignore (no file moves yet)

**Files:** Modify `.gitignore`

- [ ] **Step 1: Read current .gitignore**

```powershell
Get-Content d:\wp-fleet-toolkit\.gitignore
```

Expected: 30 lines, content matching audit.

- [ ] **Step 2: Replace `.gitignore` with expanded version**

Use the Edit tool to set the full file contents to:

```
# Environment
.env
__pycache__/
*.pyc
*.pyo
.pytest_cache/
*.egg-info/
dist/
build/

# IDE
.vscode/
.idea/
*.swp
*.swo

# Logs
logs/*.log

# OS
.DS_Store
Thumbs.db

# Data (keep structure, ignore large files)
data/baselines/
data/migrations/

# Builds reference (too large)
builds-reference/

# Node
node_modules/

# Local tool caches
.wrangler/
.claire/
.worktrees/

# Nested separate repo (kept on disk, not tracked)
CF-sites-repo/

# Root scratch artifacts (capture-then-discard from ad-hoc investigations)
/screenshot-*.png
/compare-*.png
/aof_*.html
/monroe_*.html
/livio_*.html
/*_vb.html
/*_check.html
/collect-output.json
/collect-stderr.log
/psi-result.json
```

- [ ] **Step 3: Verify git now hides previously-untracked clutter**

```powershell
$before = 231; $after = (git status --short | Measure-Object).Count; "Untracked/modified: $before -> $after"
```

Expected: count drops by ~25–40 (screenshots, html, node_modules, .wrangler, .claire, CF-sites-repo, .worktrees no longer flagged).

- [ ] **Step 4: Commit**

```powershell
git add .gitignore
git commit -m "chore(reorg): expand .gitignore for node/caches/root scratch"
```

---

## Phase 3: Cache and Empty-Stub Cleanup

### Task 3: Remove regenerable build caches

**Files:** Delete `__pycache__/` everywhere, `.pytest_cache/`, `nkp_ops.egg-info/`. These regenerate; no data loss.

- [ ] **Step 1: Preview what will be removed**

```powershell
Get-ChildItem d:\wp-fleet-toolkit -Recurse -Directory -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -in @('__pycache__','.pytest_cache','nkp_ops.egg-info') -and $_.FullName -notmatch 'builds-reference|CF-sites-repo|node_modules' } | Select-Object FullName
```

Expected: list of __pycache__ dirs under skills/, core/, agents/, cli/, projects/, tests/, scripts/; plus .pytest_cache/ and nkp_ops.egg-info/ at root.

- [ ] **Step 2: Remove them**

```powershell
Get-ChildItem d:\wp-fleet-toolkit -Recurse -Directory -Force -ErrorAction SilentlyContinue | Where-Object { $_.Name -in @('__pycache__','.pytest_cache','nkp_ops.egg-info') -and $_.FullName -notmatch 'builds-reference|CF-sites-repo|node_modules' } | Remove-Item -Recurse -Force
```

- [ ] **Step 3: Verify pytest still runs**

```powershell
python -m pytest tests/ -x --co -q 2>&1 | Select-Object -Last 5
```

Expected: collects tests without error. (`--co` = collect-only.)

- [ ] **Step 4: Commit (no tracked files changed, but make a marker commit)**

```powershell
git status --short
```

Expected: clean (caches were already gitignored). No commit needed; skip.

### Task 4: Remove empty stub directories

**Files:** `_tmp/`, `oakstest/` — confirmed 0 files each.

- [ ] **Step 1: Confirm empty**

```powershell
@('_tmp','oakstest') | ForEach-Object { $c=(Get-ChildItem "d:\wp-fleet-toolkit\$_" -Recurse -Force -ErrorAction SilentlyContinue | Measure-Object).Count; "$_ : $c items" }
```

Expected: `_tmp : 1 items` (has `CF-sites` subdir per earlier audit), `oakstest : 0 items`.

- [ ] **Step 2: Inspect `_tmp/CF-sites` before deciding**

```powershell
Get-ChildItem d:\wp-fleet-toolkit\_tmp\CF-sites -Recurse -Force | Format-Table -AutoSize
```

If empty: proceed. If non-empty: move contents to `data/_attic/2026-05-14-reorg/_tmp-CF-sites/` first.

- [ ] **Step 3: Move `_tmp/` to attic (do not delete)**

```powershell
Move-Item -Path d:\wp-fleet-toolkit\_tmp -Destination d:\wp-fleet-toolkit\data\_attic\2026-05-14-reorg\_tmp -Force
Remove-Item d:\wp-fleet-toolkit\oakstest -Force -ErrorAction SilentlyContinue
```

- [ ] **Step 4: Commit**

```powershell
git add data\_attic\
git commit -m "chore(reorg): retire _tmp/ and oakstest/ stubs"
```

---

## Phase 4: Root File Relocation (zero deletion)

### Task 5: Track CLAUDE.md

**Files:** `CLAUDE.md` (currently untracked, 4.2 KB, project policy doc).

- [ ] **Step 1: Confirm untracked**

```powershell
git ls-files CLAUDE.md
```

Expected: empty output (not tracked).

- [ ] **Step 2: Track it**

```powershell
git add CLAUDE.md
git commit -m "chore(reorg): track CLAUDE.md (project policy)"
```

### Task 6: Move root .md and asset directory

**Files:**
- Move: `BLUEPRINT.md` → `docs/blueprint/BLUEPRINT.md`
- Move: `company-logo/` → `data/assets/company-logo/`

- [ ] **Step 1: Create destinations**

```powershell
New-Item -ItemType Directory -Force -Path d:\wp-fleet-toolkit\docs\blueprint | Out-Null
New-Item -ItemType Directory -Force -Path d:\wp-fleet-toolkit\data\assets | Out-Null
```

- [ ] **Step 2: Move blueprint .md (untracked, so plain Move-Item)**

```powershell
Move-Item -Path d:\wp-fleet-toolkit\BLUEPRINT.md -Destination d:\wp-fleet-toolkit\docs\blueprint\BLUEPRINT.md
```

- [ ] **Step 3: Move the toolkit LOGO/ (untracked)**

```powershell
Move-Item -Path 'd:\wp-fleet-toolkit\COMPANY LOGO' -Destination d:\wp-fleet-toolkit\data\assets\company-logo
```

- [ ] **Step 4: Commit**

```powershell
git add docs\blueprint\ data\assets\company-logo\
git commit -m "chore(reorg): move blueprint to docs/ and the toolkit logo to data/assets/"
```

### Task 7: Move screenshot artifacts to projects/oaks_php_to_cf/

**Files:** `screenshot-*.png` (15 files, ~85 MB — Apr 1–7 from Oaks PHP→CF investigation per memory). All untracked, no code references them (verified via grep).

- [ ] **Step 1: Create destination**

```powershell
New-Item -ItemType Directory -Force -Path d:\wp-fleet-toolkit\projects\oaks_php_to_cf\snapshots\2026-04-01-original | Out-Null
New-Item -ItemType Directory -Force -Path d:\wp-fleet-toolkit\projects\oaks_php_to_cf\snapshots\2026-04-07-perf-fix | Out-Null
New-Item -ItemType Directory -Force -Path d:\wp-fleet-toolkit\projects\oaks_php_to_cf\snapshots\2026-04-07-blog-compare | Out-Null
```

- [ ] **Step 2: Move by date cluster**

```powershell
# Apr 1: site-wide capture
Get-ChildItem d:\wp-fleet-toolkit\screenshot-*.png | Where-Object { $_.LastWriteTime -lt (Get-Date '2026-04-07') } | Move-Item -Destination d:\wp-fleet-toolkit\projects\oaks_php_to_cf\snapshots\2026-04-01-original\

# Apr 7: perf fix screenshots
Get-ChildItem d:\wp-fleet-toolkit\screenshot-perf-fix-*.png | Move-Item -Destination d:\wp-fleet-toolkit\projects\oaks_php_to_cf\snapshots\2026-04-07-perf-fix\

# Apr 7: blog A/B compare
Get-ChildItem d:\wp-fleet-toolkit\compare-*-blog-*.png | Move-Item -Destination d:\wp-fleet-toolkit\projects\oaks_php_to_cf\snapshots\2026-04-07-blog-compare\
```

- [ ] **Step 3: Create PROJECT.md placeholder**

Use Write tool to create `d:\wp-fleet-toolkit\projects\oaks_php_to_cf\PROJECT.md`:

```markdown
# Oaks PHP → CF Conversion (Archive)

> Snapshot archive from April 2026 PHP/MariaDB → Astro+CF Workers test conversion. See memory `project_oaks_php_to_cf_conversion.md` for the live project state; this folder holds the visual evidence from that session.

## Contents

- `snapshots/2026-04-01-original/` — site-wide capture pre-conversion (home, blog, gallery, contact, breast-aug, doctor, menu, etc.)
- `snapshots/2026-04-07-perf-fix/` — after first round of performance fixes (home, breast-aug)
- `snapshots/2026-04-07-blog-compare/` — live vs staging blog listing/post A/B

## Origin

Captured by ad-hoc investigation; not produced by a pipeline. No script references these files.
```

- [ ] **Step 4: Verify no orphans**

```powershell
Get-ChildItem d:\wp-fleet-toolkit -File -Filter 'screenshot-*' -ErrorAction SilentlyContinue
Get-ChildItem d:\wp-fleet-toolkit -File -Filter 'compare-*' -ErrorAction SilentlyContinue
```

Expected: both return nothing.

- [ ] **Step 5: Commit**

Note: these are untracked at the source. After move they're inside `projects/` and need to be added (or the dir was gitignored — it isn't, projects/ tracks). The PNGs are large — confirm acceptable to track. If file size is a concern, add `projects/oaks_php_to_cf/snapshots/*.png` to .gitignore instead.

```powershell
git add projects\oaks_php_to_cf\PROJECT.md
git commit -m "chore(reorg): archive oaks PHP->CF investigation snapshots"
# Decision point: include the PNGs themselves?
#   - track them: `git add projects/oaks_php_to_cf/snapshots/` (adds ~85 MB to repo history)
#   - ignore them: add `projects/oaks_php_to_cf/snapshots/*.png` to .gitignore
# Default recommendation: IGNORE the binaries, keep the structure + PROJECT.md tracked.
```

If choosing IGNORE: append to `.gitignore`:

```
projects/oaks_php_to_cf/snapshots/*.png
```

then commit gitignore.

### Task 8: Move HTML investigation snapshots

**Files:**
- `aof_*.html` (5 files, ~1.5 MB, 2026-05-06) → `projects/artistry_of_face/snapshots/2026-05-06/`
- `monroe_*.html` (2 files, ~0.5 MB, 2026-05-07) → `projects/divi_vb_investigation/snapshots/monroe-2026-05-07/`
- `livio_laser.html` (1.2 MB, 2026-05-06) → `projects/divi_vb_investigation/snapshots/livio-2026-05-06/`

- [ ] **Step 1: Create destinations**

```powershell
New-Item -ItemType Directory -Force -Path d:\wp-fleet-toolkit\projects\artistry_of_face\snapshots\2026-05-06 | Out-Null
New-Item -ItemType Directory -Force -Path d:\wp-fleet-toolkit\projects\divi_vb_investigation\snapshots\monroe-2026-05-07 | Out-Null
New-Item -ItemType Directory -Force -Path d:\wp-fleet-toolkit\projects\divi_vb_investigation\snapshots\livio-2026-05-06 | Out-Null
```

- [ ] **Step 2: Move**

```powershell
Get-ChildItem d:\wp-fleet-toolkit\aof_*.html | Move-Item -Destination d:\wp-fleet-toolkit\projects\artistry_of_face\snapshots\2026-05-06\
Get-ChildItem d:\wp-fleet-toolkit\monroe_*.html | Move-Item -Destination d:\wp-fleet-toolkit\projects\divi_vb_investigation\snapshots\monroe-2026-05-07\
Move-Item d:\wp-fleet-toolkit\livio_laser.html d:\wp-fleet-toolkit\projects\divi_vb_investigation\snapshots\livio-2026-05-06\
```

- [ ] **Step 3: Create PROJECT.md for both**

Use Write tool for `d:\wp-fleet-toolkit\projects\artistry_of_face\PROJECT.md`:

```markdown
# Artistry of Face — Site Snapshots

Static HTML snapshots captured during May 2026 work on client-n.com. Related memory: `project_cf_image_transform.md` (CF Image Transform mu-plugin v1.2 deployed here).

## Contents

- `snapshots/2026-05-06/` — home, after, gallery, treatments, v11 variant
```

Use Write tool for `d:\wp-fleet-toolkit\projects\divi_vb_investigation\PROJECT.md`:

```markdown
# Divi VB Breakers Investigation

Snapshots of pages that broke or hung in Divi Visual Builder. See memory `feedback_divi_vb_breakers.md` for the ranked-cause playbook.

## Contents

- `snapshots/monroe-2026-05-07/` — monroeplasticsurgery.com VB hang investigation (vb mode + frontend check)
- `snapshots/livio-2026-05-06/` — client-o.com laser page snapshot
```

- [ ] **Step 4: Verify no orphans**

```powershell
Get-ChildItem d:\wp-fleet-toolkit -File -Filter '*.html' -ErrorAction SilentlyContinue
```

Expected: empty.

- [ ] **Step 5: Commit**

Same size consideration as Task 7 — HTML files are small (~3 MB total) so tracking them is fine.

```powershell
git add projects\artistry_of_face\ projects\divi_vb_investigation\
git commit -m "chore(reorg): archive artistry-of-face and divi-VB investigation snapshots"
```

### Task 9: Move remaining root scratch (collect-output, collect-stderr, psi-result)

**Files:**
- `collect-output.json` (0 KB, 2026-05-12) — empty stub, but preserve
- `collect-stderr.log` (0.1 KB, 2026-05-12)
- `psi-result.json` (1.3 KB, 2026-04-02 — stale)

- [ ] **Step 1: Move to attic**

```powershell
Move-Item d:\wp-fleet-toolkit\collect-output.json,d:\wp-fleet-toolkit\collect-stderr.log,d:\wp-fleet-toolkit\psi-result.json -Destination d:\wp-fleet-toolkit\data\_attic\2026-05-14-reorg\
```

- [ ] **Step 2: Verify root is clean of scratch**

```powershell
Get-ChildItem d:\wp-fleet-toolkit -File | Select-Object Name
```

Expected: only `CLAUDE.md`, `.env`, `.env.example`, `.gitignore`, `pyproject.toml`, `package.json`, `package-lock.json`.

- [ ] **Step 3: Commit**

```powershell
git add data\_attic\2026-05-14-reorg\
git commit -m "chore(reorg): attic stale root scratch (collect-*, psi-result)"
```

---

## Phase 5: New Long-Running Project Workspaces

### Task 10: Create projects/bandwidth_audit/ and move scripts

**Files:**
- Move: `scripts/fleet_bandwidth_audit.py`, `scripts/fleet_bandwidth_scan_csv.py`, `scripts/fleet_high_bandwidth_scan.py`, `scripts/diagnose_site_bandwidth.py`, `scripts/monitor_fixed_sites.py`, `scripts/monitor_client_a.py`, `scripts/self_heal_fixed_sites.py`, `scripts/build_mu_plugin_bandwidth_report.py`, `scripts/sync_fixed_sites_to_sheet.py`
- Leave in place: `data/reports/fleet-bandwidth-audit-2026-04-30/` (already correctly placed)
- Leave in place: `skills/bandwidth_audit/SKILL.md` (skill stub remains; project uses it)

- [ ] **Step 1: Confirm no cross-imports across the whole codebase**

```powershell
$names = 'fleet_bandwidth_audit','fleet_bandwidth_scan_csv','fleet_high_bandwidth_scan','diagnose_site_bandwidth','monitor_fixed_sites','monitor_client_a','self_heal_fixed_sites','build_mu_plugin_bandwidth_report','sync_fixed_sites_to_sheet'
$paths = @('d:\wp-fleet-toolkit\scripts','d:\wp-fleet-toolkit\tests','d:\wp-fleet-toolkit\skills','d:\wp-fleet-toolkit\core','d:\wp-fleet-toolkit\agents','d:\wp-fleet-toolkit\cli','d:\wp-fleet-toolkit\projects','d:\wp-fleet-toolkit\pipelines') | Where-Object { Test-Path $_ }
$names | ForEach-Object { $n=$_; Get-ChildItem $paths -Recurse -File -Filter *.py -ErrorAction SilentlyContinue | Where-Object { $_.BaseName -ne $n } | Select-String -Pattern "from scripts\.$n|import scripts\.$n" -SimpleMatch -ErrorAction SilentlyContinue | Select-Object Path,Line }
```

Expected: empty (no cross-imports). If any output, those scripts must move together — adjust Task 10's file list.

- [ ] **Step 2: Create destination**

```powershell
New-Item -ItemType Directory -Force -Path d:\wp-fleet-toolkit\projects\bandwidth_audit | Out-Null
```

- [ ] **Step 3: git mv each script (these are tracked)**

```powershell
$names = 'fleet_bandwidth_audit','fleet_bandwidth_scan_csv','fleet_high_bandwidth_scan','diagnose_site_bandwidth','monitor_fixed_sites','monitor_client_a','self_heal_fixed_sites','build_mu_plugin_bandwidth_report','sync_fixed_sites_to_sheet'
foreach ($n in $names) { $src = "scripts\$n.py"; $dst = "projects\bandwidth_audit\$n.py"; if (Test-Path "d:\wp-fleet-toolkit\$src") { git mv $src $dst } }
```

- [ ] **Step 4: Create PROJECT.md**

Use Write tool for `d:\wp-fleet-toolkit\projects\bandwidth_audit\PROJECT.md`:

```markdown
# Fleet Bandwidth Audit

Long-running project (kicked off 2026-04-30) to identify AI-scraper-driven bandwidth on the WPE fleet and apply CF "Block AI Scrapers" + AI-search-allowlist composer fixes. Blocks the WPE consolidation project. See memory `project_fleet_bandwidth_audit.md`.

## Files

| Script | Purpose |
|---|---|
| `fleet_bandwidth_audit.py` | Account-level rollup |
| `fleet_bandwidth_scan_csv.py` | CSV scan of fleet bandwidth |
| `fleet_high_bandwidth_scan.py` | Top-N high-bandwidth candidates |
| `diagnose_site_bandwidth.py` | Per-site deep dive |
| `monitor_fixed_sites.py` | On-demand monitoring after fixes |
| `monitor_client_a.py` | Single-site monitor (client-a ad-hoc) |
| `self_heal_fixed_sites.py` | Sweep + auto-correct drift on fixed sites |
| `build_mu_plugin_bandwidth_report.py` | Generate report from mu-plugin telemetry |
| `sync_fixed_sites_to_sheet.py` | Push state to Google Sheets |

## Data

- Reports: `data/reports/fleet-bandwidth-audit-2026-04-30/`
- Daily snapshots: `data/reports/fleet-bandwidth-audit-2026-04-30/monitoring/snapshots/`

## Skill stub

`skills/bandwidth_audit/SKILL.md` — runner registration (Python implementation here in this project).
```

- [ ] **Step 5: Run tests to confirm nothing broke**

```powershell
python -m pytest tests/ -x -q 2>&1 | Select-Object -Last 10
```

Expected: same pass/fail state as before reorg (no new failures caused by moves).

- [ ] **Step 6: Commit**

```powershell
git add projects\bandwidth_audit\PROJECT.md
git commit -m "chore(reorg): create projects/bandwidth_audit/ with scripts moved from scripts/"
```

### Task 11: Create projects/wpe_consolidation/ and move scripts

**Files:**
- Move: `scripts/wpe_consolidation_planner.py`, `scripts/wpe_504_risk_scan.py`, `scripts/wpe_fleet_cleanup_report.py`, `scripts/wpe_phase0_cleanup_audit.py`, `scripts/wpe_phase0b_combine_and_match.py`, `scripts/wpe_phase0b_monday_live_match.py`, `scripts/xcheck_full_corrected.py`, `scripts/xcheck_phase_a_mapping.py`, `scripts/xcheck_phase_a_monday_overlay.py`, `scripts/xcheck_phase_bc_metrics.py`, `scripts/xcheck_verify_severe.py`
- Leave in place: `data/reports/wpe-decommission-2026-04-27/`

- [ ] **Step 1: Check cross-imports across the codebase**

```powershell
$names = 'wpe_consolidation_planner','wpe_504_risk_scan','wpe_fleet_cleanup_report','wpe_phase0_cleanup_audit','wpe_phase0b_combine_and_match','wpe_phase0b_monday_live_match','xcheck_full_corrected','xcheck_phase_a_mapping','xcheck_phase_a_monday_overlay','xcheck_phase_bc_metrics','xcheck_verify_severe'
$paths = @('d:\wp-fleet-toolkit\scripts','d:\wp-fleet-toolkit\tests','d:\wp-fleet-toolkit\skills','d:\wp-fleet-toolkit\core','d:\wp-fleet-toolkit\agents','d:\wp-fleet-toolkit\cli','d:\wp-fleet-toolkit\projects','d:\wp-fleet-toolkit\pipelines') | Where-Object { Test-Path $_ }
$names | ForEach-Object { $n=$_; Get-ChildItem $paths -Recurse -File -Filter *.py -ErrorAction SilentlyContinue | Where-Object { $_.BaseName -ne $n } | Select-String -Pattern "from scripts\.$n|import scripts\.$n" -SimpleMatch -ErrorAction SilentlyContinue | Select-Object Path,Line }
```

Expected: empty.

- [ ] **Step 2: Create destination and move**

```powershell
New-Item -ItemType Directory -Force -Path d:\wp-fleet-toolkit\projects\wpe_consolidation | Out-Null
$names = 'wpe_consolidation_planner','wpe_504_risk_scan','wpe_fleet_cleanup_report','wpe_phase0_cleanup_audit','wpe_phase0b_combine_and_match','wpe_phase0b_monday_live_match','xcheck_full_corrected','xcheck_phase_a_mapping','xcheck_phase_a_monday_overlay','xcheck_phase_bc_metrics','xcheck_verify_severe'
foreach ($n in $names) { $src = "scripts\$n.py"; $dst = "projects\wpe_consolidation\$n.py"; if (Test-Path "d:\wp-fleet-toolkit\$src") { git mv $src $dst } }
```

- [ ] **Step 3: Write PROJECT.md**

Use Write tool for `d:\wp-fleet-toolkit\projects\wpe_consolidation\PROJECT.md`:

```markdown
# WPE Account Consolidation

Plan to cancel one of 6 WPE accounts (target `account-2`, est. $8.4K/yr savings). Currently blocked on bandwidth audit + fleet cleanup. See memory `project_wpe_consolidation.md`, design spec `docs/superpowers/specs/2026-04-27-wpe-account-decommission-design.md`.

## Files

| Script | Purpose |
|---|---|
| `wpe_consolidation_planner.py` | Load-simulation planner with deterministic ties |
| `wpe_504_risk_scan.py` | 504-risk scoring across fleet |
| `wpe_fleet_cleanup_report.py` | Cleanup audit rollup |
| `wpe_phase0_cleanup_audit.py` | Phase 0 audit (initial state) |
| `wpe_phase0b_*` | Phase 0b — Monday/MainWP cross-match |
| `xcheck_*` | Phases A/B/C cross-checks and verification |

## Data

- Reports: `data/reports/wpe-decommission-2026-04-27/`
```

- [ ] **Step 4: Test + commit**

```powershell
python -m pytest tests/ -x -q 2>&1 | Select-Object -Last 5
git add projects\wpe_consolidation\PROJECT.md
git commit -m "chore(reorg): create projects/wpe_consolidation/ with scripts moved"
```

### Task 12: Create projects/consent_gcm/ and move scripts

**Files:** Critical — `scan_with_cf_bypass.py` imports `scripts.scan_consent_combined`. All consent-related scripts must move together AND the import must update.

- Move: `scripts/scan_consent_gcm.py`, `scripts/scan_consent_combined.py`, `scripts/scan_with_cf_bypass.py`, `scripts/cky_apply_gcm.py`, `scripts/cky_inspect.py`, `scripts/cky_inspect_active.py`, `scripts/cky_survey_gcm_status.py`, `scripts/build_consent_report.py`, `scripts/build_consent_stakeholder_report.py`

- [ ] **Step 1: Create destination and move**

```powershell
New-Item -ItemType Directory -Force -Path d:\wp-fleet-toolkit\projects\consent_gcm | Out-Null
$names = 'scan_consent_gcm','scan_consent_combined','scan_with_cf_bypass','cky_apply_gcm','cky_inspect','cky_inspect_active','cky_survey_gcm_status','build_consent_report','build_consent_stakeholder_report'
foreach ($n in $names) { $src = "scripts\$n.py"; $dst = "projects\consent_gcm\$n.py"; if (Test-Path "d:\wp-fleet-toolkit\$src") { git mv $src $dst } }
```

- [ ] **Step 2: Fix the broken import in scan_with_cf_bypass.py**

Use Edit tool on `d:\wp-fleet-toolkit\projects\consent_gcm\scan_with_cf_bypass.py`:

- Old: `from scripts.scan_consent_combined import probe_site, combined_verdict, parse_ratio  # noqa: E402`
- New: `from projects.consent_gcm.scan_consent_combined import probe_site, combined_verdict, parse_ratio  # noqa: E402`

- Old: `import scripts.scan_consent_combined as combined_mod  # noqa: E402`
- New: `import projects.consent_gcm.scan_consent_combined as combined_mod  # noqa: E402`

- [ ] **Step 3: Verify the script can still import**

```powershell
python -c "import sys; sys.path.insert(0, 'd:\\wp-fleet-toolkit'); from projects.consent_gcm.scan_consent_combined import probe_site, combined_verdict, parse_ratio; print('OK')"
```

Expected: `OK`. If `ModuleNotFoundError`, add `__init__.py` to projects/consent_gcm/ and projects/ (may already exist).

- [ ] **Step 4: Verify projects/consent_gcm/__init__.py exists**

```powershell
if (-not (Test-Path d:\wp-fleet-toolkit\projects\consent_gcm\__init__.py)) { New-Item -ItemType File -Path d:\wp-fleet-toolkit\projects\consent_gcm\__init__.py | Out-Null }
```

- [ ] **Step 5: Write PROJECT.md**

Use Write tool for `d:\wp-fleet-toolkit\projects\consent_gcm\PROJECT.md`:

```markdown
# Consent / GCM Portfolio Scan

April–May 2026 investigation into GA4 traffic drops post-Consent Mode rollout. Result: only 2 sites confirmed losing traffic (client-t, client-s). See memory `project_consent_gcm_portfolio_scan.md`.

## Files

| Script | Purpose |
|---|---|
| `scan_consent_gcm.py` | Probe sites for GCM/Cookieyes state |
| `scan_consent_combined.py` | Combined probe + verdict |
| `scan_with_cf_bypass.py` | Wrapper that adds CF skip rule, runs probe, removes rule |
| `cky_apply_gcm.py` | Apply CookieYes GCM config |
| `cky_inspect.py` / `cky_inspect_active.py` | Inspect current state |
| `cky_survey_gcm_status.py` | Fleet survey |
| `build_consent_report.py` / `build_consent_stakeholder_report.py` | Report builders |

## Data

- Reports: `data/reports/consent-gcm-*` and `data/reports/cky-*`
```

- [ ] **Step 6: Test + commit**

```powershell
python -m pytest tests/ -x -q 2>&1 | Select-Object -Last 5
git add projects\consent_gcm\
git commit -m "chore(reorg): create projects/consent_gcm/ + fix scan_with_cf_bypass import"
```

---

## Phase 6: Pipelines Top-Level

### Task 13: Create pipelines/ directory and move pipeline-style script clusters

**Concept:** A "pipeline" is a thin orchestration script that chains existing skills against a defined list of sites. Lower-touch than a project — no separate plan/data lifecycle.

- [ ] **Step 1: Create top-level dir**

```powershell
New-Item -ItemType Directory -Force -Path d:\wp-fleet-toolkit\pipelines | Out-Null
New-Item -ItemType File -Path d:\wp-fleet-toolkit\pipelines\__init__.py | Out-Null
```

- [ ] **Step 2: Write pipelines/README.md**

Use Write tool for `d:\wp-fleet-toolkit\pipelines\README.md`:

```markdown
# Pipelines

Orchestrated multi-step workflows that chain skills against a list of sites. Distinct from:

- `skills/` — atomic capabilities (`fleet run <skill>.<verb>`)
- `projects/` — long-running initiatives with their own data/state lifecycle

A pipeline has one entry point, a target list, and produces a report — no persistent state beyond the run.

## Active pipelines

- `ai_search_rollout/` — apply CF AI-search-allowlist + min_tls + cache rule to a batch of zones
- `cf_validator_allowlist/` — push validator allowlist batches
- `image_health/` — Artistry-of-face image-health pilot (scan, transform test, QA)
- `o2o_rollout/` — Cloudflare Orange-to-Orange rollout (compliance audit, batch apply, test)
```

- [ ] **Step 3: Create pipeline subdirs**

```powershell
@('ai_search_rollout','cf_validator_allowlist','image_health','o2o_rollout') | ForEach-Object { New-Item -ItemType Directory -Force -Path "d:\wp-fleet-toolkit\pipelines\$_" | Out-Null }
```

- [ ] **Step 4: Move AI-search rollout scripts**

```powershell
$names = 'run_ai_search_client_f','run_ai_search_client_k','run_ai_search_client_c','run_ai_search_client_e','run_ai_search_setup','cf_verify_client_d'
foreach ($n in $names) { $src = "scripts\$n.py"; $dst = "pipelines\ai_search_rollout\$n.py"; if (Test-Path "d:\wp-fleet-toolkit\$src") { git mv $src $dst } }
```

- [ ] **Step 5: Move CF validator allowlist scripts**

```powershell
$names = 'cf_add_validator_allowlist','cf_push_validator_allowlist_batch'
foreach ($n in $names) { git mv "scripts\$n.py" "pipelines\cf_validator_allowlist\$n.py" }
```

- [ ] **Step 6: Move image-health scripts**

```powershell
$names = 'check-artistry-images-health','scan-artistry-images','scan-artistry-missing-dims-full','test-cf-transform-artistry','qa-image-health'
foreach ($n in $names) { git mv "scripts\$n.py" "pipelines\image_health\$n.py" }
```

- [ ] **Step 7: Move o2o rollout scripts**

```powershell
$names = 'o2o_9sites','o2o_batch','o2o_batch_run','o2o_compliance_audit','o2o_scan_dns','o2o_test_5sites'
foreach ($n in $names) { git mv "scripts\$n.py" "pipelines\o2o_rollout\$n.py" }
```

- [ ] **Step 8: Run tests**

```powershell
python -m pytest tests/ -x -q 2>&1 | Select-Object -Last 5
```

Expected: same pre/post state. Any new failure means an import broke — investigate.

- [ ] **Step 9: Commit**

```powershell
git add pipelines\
git commit -m "chore(reorg): create pipelines/ with ai_search, cf_validator, image_health, o2o"
```

---

## Phase 7: Per-Site Fixes Subdirectory

### Task 14: Group one-off site-specific fix scripts

**Files:** `apply_fixes_*.py`, `apply_o2o_base_client_c.py`, `fix_cache_client_m.py`, `diagnose_client_e.py`, `post_cutover_audit_example.py`, `check_geography_client_f.py`. These are date-locked single-use; keep tracked for audit trail.

- [ ] **Step 1: Create subdir and move**

```powershell
New-Item -ItemType Directory -Force -Path d:\wp-fleet-toolkit\scripts\_site_fixes | Out-Null
$names = 'apply_fixes_example_a','apply_fixes_example_b','apply_fixes_example_c','apply_fixes_example_d','apply_fixes_account','apply_o2o_base_client_c','fix_cache_client_m','diagnose_client_e','post_cutover_audit_example','check_geography_client_f'
foreach ($n in $names) { $src = "scripts\$n.py"; $dst = "scripts\_site_fixes\$n.py"; if (Test-Path "d:\wp-fleet-toolkit\$src") { git mv $src $dst } }
```

- [ ] **Step 2: Write scripts/_site_fixes/README.md**

Use Write tool for `d:\wp-fleet-toolkit\scripts\_site_fixes\README.md`:

```markdown
# Site-Specific Fix Scripts (Historical)

Date-locked, single-use scripts for specific site fixes. Kept tracked for audit trail / future reference, but not part of any reusable pipeline.

Each script encodes one site's fix at one point in time. Do not generalize without first lifting the pattern into `skills/` or `pipelines/`.
```

- [ ] **Step 3: Commit**

```powershell
git add scripts\_site_fixes\README.md
git commit -m "chore(reorg): group per-site one-off fixes under scripts/_site_fixes/"
```

---

## Phase 8: Reports Archive

### Task 15: Archive reports older than 30 days

**Convention:** Top-level `data/reports/` holds only the trailing 30 days. Everything older moves to `data/reports/_archive/YYYY-MM/`. Run on the cutoff of 2026-04-14 (30 days back from today).

- [ ] **Step 1: Create archive root**

```powershell
New-Item -ItemType Directory -Force -Path d:\wp-fleet-toolkit\data\reports\_archive\2026-03 | Out-Null
New-Item -ItemType Directory -Force -Path d:\wp-fleet-toolkit\data\reports\_archive\2026-04 | Out-Null
```

- [ ] **Step 2: Preview what moves**

```powershell
$cutoff = Get-Date '2026-04-14'
Get-ChildItem d:\wp-fleet-toolkit\data\reports -File | Where-Object { $_.LastWriteTime -lt $cutoff } | Select-Object Name,LastWriteTime | Format-Table -AutoSize
```

Expected: ~25–35 files (cf-rule-changes-2026-04-14.jsonl and earlier, divi reports, o2o-compliance, infra-report 2026-04-02/03, sample-monthly-report.html, etc.).

- [ ] **Step 3: Move by month**

```powershell
# 2026-03
Get-ChildItem d:\wp-fleet-toolkit\data\reports -File | Where-Object { $_.LastWriteTime.Year -eq 2026 -and $_.LastWriteTime.Month -eq 3 } | Move-Item -Destination d:\wp-fleet-toolkit\data\reports\_archive\2026-03\

# 2026-04 older than the 14th
$cutoff = Get-Date '2026-04-14'
Get-ChildItem d:\wp-fleet-toolkit\data\reports -File | Where-Object { $_.LastWriteTime.Year -eq 2026 -and $_.LastWriteTime.Month -eq 4 -and $_.LastWriteTime -lt $cutoff } | Move-Item -Destination d:\wp-fleet-toolkit\data\reports\_archive\2026-04\
```

- [ ] **Step 4: Write archive README**

Use Write tool for `d:\wp-fleet-toolkit\data\reports\_archive\README.md`:

```markdown
# Reports Archive

Reports older than 30 days are archived here, grouped by `YYYY-MM/`. Live reports stay at `data/reports/` root.

To restore: `Move-Item data/reports/_archive/<month>/<file>.csv data/reports/`.
```

- [ ] **Step 5: Commit**

```powershell
git add data\reports\_archive\
git commit -m "chore(reorg): archive reports older than 2026-04-14"
```

---

## Phase 9: Track Client Investigations Folder

### Task 16: Track data/clients/

**Files:** `data/clients/` — investigation/notes folders per client (anonymized). User confirmed: track in git.

- [ ] **Step 1: Quick sensitivity scan**

```powershell
Get-ChildItem d:\wp-fleet-toolkit\data\clients -Recurse -File | ForEach-Object { Select-String -Path $_.FullName -Pattern '(password|api[_-]?key|secret|token|bearer|authorization)' -SimpleMatch -ErrorAction SilentlyContinue } | Select-Object Path,Line -First 20
```

Expected: ideally empty. If matches found, **STOP** — reclassify with operator before tracking. (Sensitive content in git history is hard to remove.)

- [ ] **Step 2: Add to git**

```powershell
git add data\clients\
git status --short data\clients\ | Select-Object -First 10
```

- [ ] **Step 3: Commit**

```powershell
git commit -m "chore(reorg): track data/clients/ investigations"
```

---

## Phase 10: Final Verification

### Task 17: Holistic sanity check

- [ ] **Step 1: Tests pass**

```powershell
python -m pytest tests/ -q 2>&1 | Select-Object -Last 10
```

Expected: same pass count as pre-reorg (baseline taken in Phase 1 informally — pre-reorg you had 11 tracked modifications; tests should reflect current code state).

- [ ] **Step 2: CLI still loads**

```powershell
python -c "from cli.main import app; print('CLI OK')"
```

Expected: `CLI OK`.

- [ ] **Step 3: Skills discoverable**

```powershell
python -c "from core.registry import discover_skills; import json; print(json.dumps(sorted(discover_skills().keys())))"
```

Expected: JSON list of skill names — same set as before reorg.

- [ ] **Step 4: Repo size delta**

```powershell
$total = (Get-ChildItem d:\wp-fleet-toolkit -Recurse -Force -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum).Sum; "Total wp-fleet-toolkit: $([math]::Round($total/1GB,2)) GB"
git status --short | Measure-Object | Select-Object Count
```

Expected: roughly same total (we moved, didn't delete). Untracked count down from 231 → under 30.

- [ ] **Step 5: List remaining root files (should be minimal)**

```powershell
Get-ChildItem d:\wp-fleet-toolkit -File | Select-Object Name
```

Expected exactly: `.env`, `.env.example`, `.gitignore`, `CLAUDE.md`, `package.json`, `package-lock.json`, `pyproject.toml`.

- [ ] **Step 6: No orphan code references across the whole codebase**

```powershell
$paths = @('d:\wp-fleet-toolkit\scripts','d:\wp-fleet-toolkit\tests','d:\wp-fleet-toolkit\skills','d:\wp-fleet-toolkit\core','d:\wp-fleet-toolkit\agents','d:\wp-fleet-toolkit\cli','d:\wp-fleet-toolkit\projects','d:\wp-fleet-toolkit\pipelines')
Get-ChildItem $paths -Recurse -File -Filter *.py -ErrorAction SilentlyContinue | Select-String -Pattern "from scripts\.|import scripts\." -SimpleMatch -ErrorAction SilentlyContinue | Where-Object { $_.Path -notmatch '_site_fixes' } | Select-Object Path,LineNumber,Line
```

Expected: empty (the one known import was fixed in Task 12). Any output means a move broke something — investigate before merging.

- [ ] **Step 7: Final commit and merge prep**

```powershell
git log --oneline main..HEAD
```

Expected: ~12 reorg commits.

```powershell
git status
```

Expected: clean working tree.

### Task 18: Open PR (or fast-forward main)

- [ ] **Step 1: Push branch**

```powershell
git push -u origin chore/reorg-2026-05-14
```

- [ ] **Step 2: Open PR via gh CLI**

```powershell
gh pr create --title "chore: wp-fleet-toolkit workspace reorganization" --body @'
## Summary
- Sort scripts/ into `pipelines/` (ai_search, cf_validator, image_health, o2o) and `projects/` (bandwidth_audit, consent_gcm, wpe_consolidation, oaks_php_to_cf, artistry_of_face, divi_vb_investigation)
- Per-site one-offs grouped under `scripts/_site_fixes/`
- Reports older than 30 days archived under `data/reports/_archive/YYYY-MM/`
- Root cleaned of screenshots/HTML/scratch (moved to project workspaces or data/_attic/)
- Track `CLAUDE.md` and `data/clients/`
- Expand `.gitignore` (node_modules, .wrangler, .claire, .worktrees, CF-sites-repo, root scratch patterns)
- Zero deletions: anything ambiguous lives in `data/_attic/2026-05-14-reorg/`

## Test plan
- [ ] `python -m pytest tests/ -q` passes
- [ ] `python -c "from cli.main import app"` succeeds
- [ ] Root contains only 7 files (env, gitignore, CLAUDE.md, pyproject, package files)
- [ ] No broken `from scripts.*` imports
'@
```

---

## Self-Review Checklist (run before declaring complete)

- [ ] Every `.md` file present at start is still present somewhere (root, project workspace, docs, or attic) — none deleted.
- [ ] Every Python file moved is reachable via its new path; no `ModuleNotFoundError` in tests.
- [ ] `git mv` was used for tracked files (preserves history). Audit with: `git log --follow --diff-filter=R -- <new-path>`.
- [ ] `data/_attic/2026-05-14-reorg/` has a README explaining the 30-day removal window.
- [ ] `docs/_attic/` exists even if empty (for future displaced .md).
- [ ] No secrets accidentally tracked from `data/clients/` (Task 16 Step 1).
- [ ] `.gitignore` covers all noise sources observed in audit.

---

## Rollback

If anything in Phase 5–8 goes wrong:

```powershell
# Restore single moved script
git mv projects\<area>\<script>.py scripts\<script>.py

# Or roll back a whole task by reverting the commit
git log --oneline | Select-Object -First 20
git revert <commit-sha>
```

The attic in `data/_attic/2026-05-14-reorg/` is the safety net for non-git-tracked moves.

---

## Execution Handoff

Plan complete. Two execution options:

**1. Subagent-Driven (recommended for this scope)** — fresh subagent per phase, review between phases, fast iteration. Uses `superpowers:subagent-driven-development`.

**2. Inline Execution** — I execute phases in this session with checkpoints at end of each phase. Uses `superpowers:executing-plans`.
