"""Small aggregate-only capability for Homepage's server-side Custom API widget."""
import hmac
from aiohttp import web


def summary(state, reports, transport_connected):
    live = bool(state.get('connected'))
    team = state.get('team', [])
    known = live and bool(team) and all(member.get('state') in ('idle', 'busy', 'ringing') for member in team)
    busy = sum(member.get('state') == 'busy' for member in team) if known else None
    ringing = sum(member.get('state') == 'ringing' for member in team) if known else None

    def device(name):
        report = reports.get('devices', {}).get(name, {})
        if report.get('age_seconds') is None:
            return 'Waiting'
        if not report.get('online'):
            # An old report cannot establish whether a device is frozen now.
            return 'Frozen' if report.get('render_stalled') and report['age_seconds'] < 35 else 'Offline'
        return 'Online'

    # This explicit allowlist is the complete response, never the full state.
    return {
        'schema_version': 1,
        'pbx': 'Online' if live else ('Stale' if transport_connected else 'Offline'),
        'spaceagon': device('spaceagon'),
        'waveshare': device('waveshare'),
        'busy': f'{busy} / {len(team)}' if known else 'Unknown',
        'team_busy': busy,
        'team_ringing': ringing,
        'team_total': len(team),
        'counts_available': known,
    }


def validate_token(token):
    if not isinstance(token, str) or len(token) < 32 or not token.isascii() or any(c.isspace() for c in token):
        raise ValueError('HOMEPAGE_TOKEN must be at least 32 ASCII characters without whitespace')


def add_routes(app, token, get_summary):
    validate_token(token)
    async def state(request):
        supplied = request.headers.get('Authorization', '')
        if not supplied.isascii() or not hmac.compare_digest(supplied, 'Bearer '+token):
            return web.json_response({'error': 'unauthorized'}, status=401, headers={'WWW-Authenticate': 'Bearer'})
        if 'Origin' in request.headers:
            return web.json_response({'error': 'server_requests_only'}, status=403)
        return web.json_response(get_summary())

    app.router.add_get('/v1/homepage', state)
