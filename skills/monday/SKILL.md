# Monday.com Skills

Skills for integrating with Monday.com boards for site status and project tracking.

## Shared Infrastructure
- `client.py` — Monday.com GraphQL API client (direct API, not MCP)

## Skills

| Skill | Description | Inputs |
|-------|-------------|--------|
| `monday.site_status` | Get site status (active/cancelling/cancelled) | target (domain) |

## Configuration
- `data/standards/monday-config.yml` — Board ID, column mappings, status mappings
- `MONDAY_API_TOKEN` env var — Monday.com API token
- `MONDAY_BOARD_ID` env var — Board ID for site tracking

## Graceful Degradation
If `MONDAY_API_TOKEN` is not set, the skill returns `status: "unknown"` instead of failing. This allows CF skills that optionally check Monday to continue working without Monday configured.
