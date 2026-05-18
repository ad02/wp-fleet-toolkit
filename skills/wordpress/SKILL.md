# WordPress Skills

Skills for WordPress-level diagnostics and management via SSH + WP-CLI and MainWP.

## Shared Infrastructure
- `mainwp_client.py` — MainWP REST API client (singleton, Bearer auth, v2→v1 fallback)

## Skills

| Skill | Description | Inputs |
|-------|-------------|--------|
| `wordpress.php_check` | PHP error log analysis via SSH | target (install), optional: lines |
| `wordpress.security_scan` | Security checks via SSH + WP-CLI | target (install) |

## Configuration
- `MAINWP_URL` + `MAINWP_API_KEY` — MainWP dashboard credentials
- `WPE_SSH_KEY_PATH` — SSH key for WP Engine access

## Usage
```bash
fleet run wordpress.php_check --target drjones
fleet run wordpress.security_scan --target drjones
```
