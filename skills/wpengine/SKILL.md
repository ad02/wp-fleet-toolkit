# WP Engine Skills

Skills for managing WP Engine infrastructure across multiple accounts (account-1-6) with 200+ WordPress sites.

## Shared Infrastructure
- `client.py` — WPE REST API client (singleton, Basic auth, pagination, install cache)
- `ssh.py` — SSH + WP-CLI client (paramiko, async via to_thread)

## Skills

| Skill | Description | Inputs |
|-------|-------------|--------|
| `wpengine.install_info` | List installs with versions, domains, status | target (account/install/all) |
| `wpengine.site_health` | Combined health: API metrics + SSH error log | target (domain/install) |
| `wpengine.cpu_monitor` | CPU killer detection via usage metrics | target (account) |
| `wpengine.backup` | Create/list WPE backups | target, optional: action |
| `wpengine.cache_manage` | Purge WPE caches | target (domain/install) |
| `wpengine.plugin_audit` | Plugin compliance vs standards (via MainWP) | target |
| `wpengine.environment` | Staging vs production comparison | target (install) |

## Configuration
- `WPE_API_USER` + `WPE_API_PASSWORD` — WPE API Basic auth credentials
- `WPE_SSH_KEY_PATH` — Path to Ed25519 SSH key (default: ~/.ssh/wpengine_ed25519)
- `data/standards/required-plugins.yml` — Required + banned plugin lists

## Usage
```bash
fleet run wpengine.install_info --target account-3
fleet run wpengine.site_health --target drjones.com
fleet run wpengine.cpu_monitor --target account-3
fleet run wpengine.backup --target drjones.com
fleet run wpengine.plugin_audit --target account-1
```
