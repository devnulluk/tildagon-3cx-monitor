# Homepage × Mission Control

A supported Homepage Custom API service widget, with a separate aggregate-only broker capability. No Homepage fork or plugin build is needed.

The card links to `/admin` for normal Authentik sign-in and displays 3CX freshness, Spaceagon status, Waveshare status and the number of monitored team members on calls. Homepage polls every ten seconds, from its server. The widget cannot administer the broker or retrieve caller names, numbers, individual extensions, calendar entries, presence, notifications, secrets or session IDs.

## Installation / agent handoff

1. Back up both stacks' compose/environment files and Homepage's `services.yaml`. Preserve the existing group layout and authentication. Check the current image and source revision before changing either service.
2. Build/deploy this repository's broker version `0.14.0` or a later compatible release. This is a locally built image, not a promise that a registry tag exists. Build `Dockerfile` at the repository root. In Arcane, use a Git branch reference such as `#main`; immutable commit references may need a temporary branch. Never deploy an older sample compose over a working private stack.
3. Generate a distinct random secret (at least 32 characters) on the Docker host, without printing it into chat or committing it. Set **the same value** as `HOMEPAGE_TOKEN` in the broker and `HOMEPAGE_VAR_SPACEPORT_TOKEN` in Homepage. A `.env` entry alone does not pass a variable into a container: merge the environment entries from [compose.example.yaml](compose.example.yaml) into the actual services. Store private environment/secret files with restricted permissions. Keep all existing tokens unchanged.
4. Use a network already shared by Homepage and the broker, with a working Docker DNS name for the broker. The example uses `spaceport-broker`; replace it with the actual reachable container/service alias. The widget URL is the internal `http://…:8787/v1/homepage`, **not** the browser's Authentik-protected `/admin` URL. Keep the endpoint private; no new public route, host port or authentication bypass is required. If the containers do not already share a suitable network, review a dedicated connection rather than attaching broad unrelated networks.
5. Merge [services.example.yaml](services.example.yaml) into the appropriate existing group. Change `href` to the browser-facing HTTPS `/admin` URL, and `widget.url` to the private broker URL. Do not put the secret in `services.yaml`, a Docker label, a URL, JavaScript, an iframe, a bookmark or `siteMonitor`. The `{{HOMEPAGE_VAR_SPACEPORT_TOKEN}}` placeholder is resolved by Homepage.
6. Recreate only the changed services, keeping persistent volumes. Preserve any fixed broker network address, OIDC backchannel, private proxy exception, 3CX credentials/grant and SQLite/calendar data. In Arcane use **Never pull** for the local image, and leave **Recreate changed volumes** off. Refresh Homepage's configuration cache after its environment is updated.

The service card uses the standard `mdi-space-station` icon. Adapt its group and appearance to the existing dashboard. The four mappings can also be shown with `display: list`.

## Verify before declaring success

From the Homepage container, use an HTTP client with the widget token read from its environment. Avoid shell tracing or printing the Authorization header. Confirm:

- `/v1/homepage` returns HTTP 200 and only the documented schema. Verify through the actual Homepage server-side widget proxy and then visually in the dashboard.
- No token and an incorrect token return 401. POST returns 405. The widget token must return 401 on `/v1/state`, `/admin/api/state`, `/lookup/api/status` and `/tablet/api/state`, and must not make calls, set DND or send notifications.
- Clicking the card opens Mission Control and requires the authorised Authentik account, with no widget token in the browser URL. Signing out still locks both human consoles.
- Inspect browser requests/responses to ensure the widget token is not exposed by the installed Homepage version/configuration. Keep Homepage's own access restrictions.
- Existing device polling and settings acknowledgements still work. Do not send real notifications or place calls merely to test this widget.

The integration is disabled when `HOMEPAGE_TOKEN` is empty (`/v1/homepage` returns 404). A short, non-ASCII, whitespace-containing or reused capability prevents startup, rather than silently accepting weak configuration.

## Data contract

See [response.example.json](response.example.json). This endpoint returns 200 for a valid request even when 3CX or devices are offline, so Homepage can display the fault.

| Field | Meaning |
|---|---|
| `schema_version` | Contract version, currently 1 |
| `pbx` | `Online`, `Stale` (transport connected, old snapshot), or `Offline` |
| `spaceagon`, `waveshare` | `Waiting` before any report, `Online`, `Frozen` for current reports with stalled rendering, or `Offline` for stale reports |
| `busy` | Busy team members / monitored total; `Unknown` if the PBX snapshot or any team member is unknown |
| `team_busy`, `team_ringing` | Aggregate counts, or `null` when unavailable; ringing is separate from busy |
| `team_total` | Number of monitored team members; does not include the own extension unless also configured as a team member |
| `counts_available` | Whether all monitored team states are current and known |

Counts describe monitored people, not call legs or company-wide queue totals. Unknown data is never presented as zero activity. Device freshness and frame counters use the same broker reports as Mission Control. No external caller lookup, calendar request or device command is triggered by a widget poll.

## Rollback / revoke

Remove this service card or its widget and the Homepage environment variable. Remove `HOMEPAGE_TOKEN` from the broker and recreate it to revoke access and disable the route. Restore the saved compose/environment if a deployment fails. Never roll back by removing Authentik or exposing a device/admin capability to Homepage.

## References

- [Homepage Custom API widget](https://gethomepage.dev/widgets/services/customapi/): field mappings, custom headers and refresh interval in milliseconds.
- [Homepage environment secrets](https://gethomepage.dev/installation/docker/#using-environment-secrets): `HOMEPAGE_VAR_` / `HOMEPAGE_FILE_` substitution.
