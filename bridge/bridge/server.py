"""Small authenticated badge-facing HTTP service and command-line entry point."""

import argparse
import asyncio
import hmac
import json
import logging
import math
import os
import re
import time
from pathlib import Path

from aiohttp import web

from .config import load_config, validate_config, validate_weather_config
from .model import build_state, normalize_number
from .transport import ThreeCXTransport


def _stale(config, source):
    age = source.age_seconds
    return (not math.isfinite(age)
            or age > float(config.get("stale_after_seconds", 5)))


def create_app(config, source, token=None, demo=False, control_token=None, actions=None, presence_provider=None, phonebook=None, weather=None,
               notify_token=None, notifications=None, ntfy_subscriber=None, caller_book=None, lookup_admin_token=None, calendar=None, photos=None):
    if not demo and (not isinstance(token, str) or len(token) < 24):
        raise ValueError("BRIDGE_TOKEN must contain at least 24 characters")
    if token is not None and (not isinstance(token, str) or not token.isascii()
                              or any(c.isspace() for c in token)):
        raise ValueError("BRIDGE_TOKEN must be ASCII without whitespace")
    if control_token is not None:
        if (not isinstance(control_token, str) or len(control_token) < 24
                or not control_token.isascii() or any(c.isspace() for c in control_token)):
            raise ValueError("BRIDGE_CONTROL_TOKEN must be at least 24 ASCII characters without whitespace")
        if token and hmac.compare_digest(control_token, token):
            raise ValueError("Read and control tokens must be different")
    if notify_token is not None:
        if (not isinstance(notify_token, str) or len(notify_token) < 24 or not notify_token.isascii()
                or any(c.isspace() or ord(c) < 33 or ord(c) > 126 for c in notify_token)):
            raise ValueError("NOTIFY_TOKEN must be at least24 ASCII characters without whitespace")
        if any(value and hmac.compare_digest(notify_token, value) for value in (token, control_token)):
            raise ValueError("Notification, read and control tokens must be different")
    homepage_token = os.environ.get('HOMEPAGE_TOKEN', '') if not demo else ''
    if homepage_token:
        from .homepage import validate_token as validate_homepage_token
        validate_homepage_token(homepage_token)
        if any(value and value.isascii() and hmac.compare_digest(homepage_token, value) for value in
               (token, control_token, notify_token, lookup_admin_token or os.environ.get('LOOKUP_ADMIN_TOKEN'),
                os.environ.get('ADMIN_TOKEN'), os.environ.get('TABLET_TOKEN'))):
            raise ValueError('Homepage capability must be independent')
    from .notifications import NotificationBroker, ntfy_from_env
    if notifications is None:
        notifications = NotificationBroker()
    if demo:
        ntfy_subscriber = None
    elif ntfy_subscriber is None:
        try:
            ntfy_subscriber = ntfy_from_env(notifications)
        except ValueError:
            logging.getLogger(__name__).warning("NTFY configuration is invalid; call monitoring remains enabled")
    if actions is None and control_token:
        from .actions import ActionController
        actions = ActionController(source, config, demo=demo, presence_provider=presence_provider)
    if phonebook is None and presence_provider is not None and config.get("phonebook_lookup") is True and not demo:
        from .contacts import PhonebookResolver
        phonebook = PhonebookResolver(presence_provider, country_code=config.get("country_code", "44"))
    if not demo:
        from .caller_lookup import CallerBook, OpenAIBusinessLookup
        lookup_admin_token = lookup_admin_token or os.environ.get("LOOKUP_ADMIN_TOKEN", "")
        if caller_book is None and lookup_admin_token:
            key = os.environ.get("OPENAI_API_KEY", "")
            key_file = os.environ.get("OPENAI_API_KEY_FILE", "")
            if key_file and not key:
                key = Path(key_file).read_text().strip()
            caller_book = CallerBook(os.environ.get("CALLER_BOOK_FILE", "/data/caller-book.sqlite3"),
                OpenAIBusinessLookup(key, os.environ.get("OPENAI_LOOKUP_MODEL", "gpt-5-mini")) if key else None,
                daily_limit=int(os.environ.get("OPENAI_LOOKUP_DAILY_LIMIT", "10")))
        if caller_book is not None and (not isinstance(lookup_admin_token, str) or len(lookup_admin_token) < 24
                or not lookup_admin_token.isascii() or any(c.isspace() for c in lookup_admin_token)
                or any(value and hmac.compare_digest(lookup_admin_token, value) for value in (token, control_token, notify_token))):
            raise ValueError("Lookup admin token must be separate and at least 24 ASCII characters")
    else:
        caller_book = None
    weather_config = validate_weather_config(config.get("weather", {"enabled": False}))
    if demo:
        weather = None
    elif weather is None and weather_config["enabled"]:
        from .weather import WeatherService
        weather = WeatherService(weather_config["latitude"], weather_config["longitude"],
                                 location=weather_config["location"], timezone=weather_config["timezone"],
                                 api_key=os.environ.get("WEATHER_API_KEY") or None)

    if calendar is None and not demo and os.environ.get("CALENDAR_CONFIG_FILE"):
        from .calendar import CalendarService
        calendar_path = Path(os.environ["CALENDAR_CONFIG_FILE"])
        if not calendar_path.exists() and os.environ.get("CALENDAR_CONFIG_JSON"):
            calendar_path.write_text(os.environ["CALENDAR_CONFIG_JSON"], encoding="utf-8")
            os.chmod(calendar_path, 0o600)
        calendar = CalendarService(os.environ["CALENDAR_CONFIG_FILE"])

    from .admin import DeviceCommands
    device_commands = DeviceCommands()
    partner = None
    if not demo and os.environ.get('ADMIN_TOKEN'):
        from .partner import PartnerSettings
        seed = json.loads(os.environ['PARTNER_PROFILE_JSON']) if os.environ.get('PARTNER_PROFILE_JSON') else None
        partner = PartnerSettings(os.environ.get('PARTNER_SETTINGS_FILE', '/data/partner-settings.json'), config, seed)
        partner.apply_speed_dial(actions)

    if photos is None and not demo and os.environ.get('ADMIN_TOKEN'):
        from .photos import Photos
        photos = Photos(os.environ.get('PHOTO_FRAME_DB','/data/photos.sqlite3'))

    def authorized(request, expected_token):
        value = request.headers.get("Authorization", "")
        return bool(expected_token and value.isascii()
                    and hmac.compare_digest(value, "Bearer " + expected_token))

    @web.middleware
    async def no_store(request, handler):
        try:
            response = await handler(request)
        except web.HTTPException as exc:
            exc.headers["Cache-Control"] = "no-store"
            exc.headers["X-Content-Type-Options"] = "nosniff"
            raise
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    logo_store = None
    if caller_book is not None:
        from .logos import Logos
        logo_store = Logos(caller_book)

    from .call_media import CallMedia
    media = CallMedia(os.environ.get('CALL_MEDIA_DB','/data/call-media.sqlite3')) if not demo and os.environ.get('ADMIN_TOKEN') else None
    if media:
        async def media_lifetime(app):
            yield
            media.close()

    speech = None
    if media and os.environ.get('PIPER_URL') and os.environ.get('PIPER_TOKEN_FILE'):
        from .announcements import Announcements
        try:
            speech = Announcements(os.environ.get('ANNOUNCEMENTS_DB','/data/announcements.sqlite3'),os.environ['PIPER_URL'],os.environ['PIPER_TOKEN_FILE'])
        except (OSError,ValueError,__import__('sqlite3').Error):
            logging.getLogger(__name__).warning('Caller announcements unavailable; call monitoring remains enabled')

    async def state(request):
        if token:
            expected = "Bearer " + token
            supplied = request.headers.get("Authorization", "")
            if not supplied.isascii() or not hmac.compare_digest(supplied, expected):
                return web.json_response({"error": "unauthorized"}, status=401,
                                         headers={"WWW-Authenticate": "Bearer"})
        if 'ringtone' in request.query:
            raw=media.asset(request.query['ringtone']) if media else None
            if raw is None and speech:raw=speech.asset(request.query['ringtone'])
            return web.Response(body=raw,content_type='audio/wav') if raw else web.json_response({'error':'not_found'},status=404)
        if 'photo' in request.query:
            raw=photos.asset(request.query['photo']) if photos else None
            if raw is None:return web.json_response({'error':'not_found'},status=404)
            return web.Response(body=raw,content_type='application/octet-stream')
        if 'logo' in request.query:
            raw = logo_store.asset(request.query['logo']) if logo_store else None
            if raw is None and media:raw=media.asset(request.query['logo'],'pixels')
            if raw is None:return web.json_response({'error':'not_found'},status=404)
            return web.Response(body=raw,content_type='application/octet-stream')
        state_config = partner.model_config(config) if partner else dict(config)
        if caller_book is not None:
            try:
                state_config["caller_book"] = caller_book.names()
            except Exception:
                # Optional storage must never take down phone monitoring.
                pass
        if phonebook is not None:
            state_config["phonebook_contacts"] = phonebook.cached_contacts()
            state_config["directory_names"] = phonebook.cached_extensions()
        if speech:
            state_config['phonebook_contacts']=dict(speech.contact_names(),**state_config.get('phonebook_contacts',{}))
        body = build_state(state_config, source.snapshot, connected=source.connected,
                           age_seconds=source.age_seconds, demo=demo,
                           status=source.status)
        if photos:body["photo_frame"]=photos.snapshot()
        if partner:
            partner.decorate(body)
        if phonebook is not None and body["connected"]:
            manual = {normalize_number(number, config.get("country_code", "44")) for number in state_config.get("contacts", {})}
            numbers = []
            for call in body["own"]["calls"]:
                number = call.get("peer_number")
                if call.get("kind") != "internal" and normalize_number(number, config.get("country_code", "44")) not in manual:
                    numbers.append(number)
            phonebook.observe(numbers)
            extensions = [call.get("peer_extension") for member in [body["own"]] + body["team"]
                          for call in member["calls"]
                          if call.get("kind") == "internal" and not call.get("peer_first_name")]
            phonebook.observe_extensions(extensions)
        elif phonebook is not None:
            phonebook.observe([])
            phonebook.observe_extensions([])
        if caller_book is not None and body["connected"]:
            from .caller_lookup import named, number_key
            for call in body["own"]["calls"]:
                number = number_key(call.get("peer_number"))
                if call.get("kind") == "internal" or call.get("peer_extension") or not number:
                    continue
                # Give 3CX's personal/company book first chance. A review or
                # cache hit is applied by the model without any network read.
                complete = phonebook is None or (hasattr(phonebook, "lookup_complete") and phonebook.lookup_complete(number))
                try:
                    caller_book.observe(number, call.get("direction", ""),
                        eligible=complete and not named(call.get("peer_name")))
                    logo_store.observe(number)
                    logo = logo_store.metadata(number)
                    if logo:call['logo_id']=logo['id'];call['logo_mode']=logo['mode']
                except Exception:
                    pass
        if media:media.decorate(body)
        if speech:
            try:speech.decorate(body)
            except (__import__('sqlite3').Error,ValueError):speech.status='speech_unavailable'
        body["own"]["presence"] = (dict(actions.own_presence) if actions else
                                      {"state": "unknown", "confirmed": False,
                                       "profile": "", "age_seconds": None})
        controls = dict(actions.capabilities()) if actions else {}
        controls["enabled"] = bool(control_token and actions)
        controls.setdefault("call", controls.get("call_enabled", False))
        controls.setdefault("dnd", controls.get("dnd_enabled", False))
        controls.setdefault("targets", controls.get("speed_dials", []))
        body["controls"] = controls
        body["phonebook"] = {"enabled": phonebook is not None, "scope": "company_and_personal" if phonebook is not None else ""}
        body["calendar"] = calendar.snapshot() if calendar is not None else {"enabled": False}
        body["device_commands"] = device_commands.snapshot()
        if weather is None:
            body["weather"] = {"enabled": False}
        else:
            try:
                body["weather"] = dict(weather.snapshot())
            except Exception:
                # Weather must never interrupt call monitoring or expose a
                # provider error containing an API key/location request URL.
                body["weather"] = {"enabled": True, "available": False, "status": "unavailable",
                                   "error": "Weather update unavailable",
                                   "rain_next_hour": {"status": "unknown", "precipitation_mm": None}}
        try:
            body["notifications"] = list(notifications.snapshot())[:16]
        except Exception:
            body["notifications"] = []
        # Keep Unicode notification payloads small enough for the badge's
        # bounded snapshot reader; escaping every character can triple size.
        return web.json_response(body, dumps=lambda value: json.dumps(value, ensure_ascii=False, separators=(",", ":")))

    async def notify(request):
        if not notify_token:
            return web.json_response({"error": "notifications_disabled"}, status=503)
        if not authorized(request, notify_token):
            return web.json_response({"error": "unauthorized"}, status=401,
                                     headers={"WWW-Authenticate": "Bearer"})
        if "Origin" in request.headers:
            return web.json_response({"error": "browser_request_denied"}, status=403)
        try:
            if request.content_type != "application/json":
                raise ValueError()
            # Only this route permits the larger notification request. Existing
            # call/DND control bodies retain the application's1024-byte limit.
            data = await request.clone(client_max_size=4096).json()
            result = notifications.submit(data)
        except web.HTTPRequestEntityTooLarge:
            raise
        except (ValueError, TypeError, KeyError, UnicodeError):
            return web.json_response({"error": "invalid_request", "message": "Invalid notification request"}, status=400)
        except Exception:
            logging.getLogger(__name__).error("Notification backend failed")
            return web.json_response({"error": "notification_failure"}, status=500)
        return web.json_response(result, status=202 if result.get("status") in ("accepted", "updated") else 200)

    async def control(request):
        if not control_token or actions is None:
            return web.json_response({"error": "controls_disabled", "message": "Controls are not configured"}, status=503)
        if not authorized(request, control_token):
            return web.json_response({"error": "unauthorized"}, status=401,
                                     headers={"WWW-Authenticate": "Bearer"})
        if "Origin" in request.headers:
            return web.json_response({"error": "browser_request_denied"}, status=403)
        try:
            if request.content_type != "application/json":
                raise ValueError()
            data = await request.json()
            action = request.match_info["action"]
            required = {"request_id", "session_id", "target" if action == "call" else "enabled"}
            if not isinstance(data, dict) or set(data) != required:
                raise ValueError()
            for field in ("request_id", "session_id"):
                value = data[field]
                pattern = r"[0-9a-f]{32}" if field == "session_id" else r"[A-Za-z0-9_-]{16,96}"
                if not isinstance(value, str) or not re.fullmatch(pattern, value):
                    raise ValueError()
            if action == "call":
                if not isinstance(data["target"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,24}", data["target"]):
                    raise ValueError()
            elif not isinstance(data["enabled"], bool):
                raise ValueError()
        except web.HTTPRequestEntityTooLarge:
            raise
        except (ValueError, TypeError, KeyError):
            return web.json_response({"error": "invalid_request", "message": "Invalid control request"}, status=400)
        try:
            if action == "call":
                result = await actions.make_call(data["target"], data["request_id"], data["session_id"])
            else:
                result = await actions.set_dnd(data["enabled"], data["request_id"], data["session_id"])
        except Exception as error:
            from .actions import ActionError
            if isinstance(error, ActionError):
                return web.json_response({"error": error.code, "message": error.message}, status=error.http_status)
            logging.getLogger(__name__).error("Control backend failed")
            return web.json_response({"error": "control_failure", "message": "Control request failed"}, status=500)
        return web.json_response(result, status=202 if result.get("status") in ("pending", "unknown") else 200)

    async def health(request):
        stale = _stale(config, source)
        healthy = bool(source.connected and not stale)
        return web.json_response({"status": "ok" if healthy else "degraded",
                                  "connected": bool(source.connected),
                                  "stale": stale, "demo": demo},
                                 status=200 if healthy else 503)

    app = web.Application(middlewares=[no_store], client_max_size=1024)
    if media:app.cleanup_ctx.append(media_lifetime)
    if speech:
        async def speech_lifetime(app):
            await speech.start()
            speech.warm_source=presence_provider; speech.warm_config=config; speech.warm_partner=partner.snapshot() if partner else None
            speech.start_prewarm();warmup=speech.warm_task
            yield
            warmup.cancel()
            await asyncio.gather(warmup,return_exceptions=True)
            await speech.close()
        app.cleanup_ctx.append(speech_lifetime)
    if photos:
        async def photo_lifetime(app):
            yield
            photos.close()
        app.cleanup_ctx.append(photo_lifetime)
    if not demo:
        from .oidc import SignIn
        sign_in = SignIn.from_env()
        if sign_in:
            if not os.environ.get('ADMIN_TOKEN'):
                raise ValueError('OIDC requires Mission Control to be configured')
            app.middlewares.append(sign_in.middleware(os.environ['ADMIN_TOKEN'], lookup_admin_token))
            app.cleanup_ctx.append(sign_in.lifetime)
    app.router.add_get("/v1/state", state)
    async def device_report(request):
        if not authorized(request,token):return web.json_response({'error':'unauthorized'},status=401)
        if 'Origin' in request.headers:return web.json_response({'error':'browser_request_denied'},status=403)
        try:
            if request.content_type!='application/json':raise ValueError()
            data=await request.clone(client_max_size=4096).json()
            device_commands.report(data)
        except (ValueError,TypeError,KeyError):return web.json_response({'error':'invalid_report'},status=400)
        return web.json_response({'ok':True})
    app.router.add_post("/v1/state",device_report)
    app.router.add_get("/healthz", health)
    app.router.add_post("/v1/control/{action:call|dnd}", control)
    app.router.add_post("/v1/notify", notify)
    if homepage_token:
        from .homepage import add_routes as add_homepage_routes, summary as homepage_summary
        def get_homepage_summary():
            # Model cached PBX data only. Never observe numbers, start lookups,
            # load logos/calendar, or expose call/control/session details.
            snapshot = build_state(config, source.snapshot, connected=source.connected,
                                   age_seconds=source.age_seconds, status=source.status)
            return homepage_summary(snapshot, device_commands.admin_snapshot(), source.connected)
        add_homepage_routes(app, homepage_token, get_homepage_summary)
    if not demo and os.environ.get('TABLET_TOKEN'):
        tablet_token=os.environ['TABLET_TOKEN']
        if any(value and hmac.compare_digest(tablet_token,value) for value in (token,control_token,notify_token,lookup_admin_token,os.environ.get('ADMIN_TOKEN'))):
            raise ValueError('Tablet capability must be independent')
        from .tablet import add_routes as add_tablet_routes
        async def tablet_state(request):
            response=await state(request.clone(rel_url=request.rel_url.with_query({}),headers={'Authorization':'Bearer '+token}))
            return json.loads(response.text)
        add_tablet_routes(app,tablet_token,tablet_state,device_commands)
    if not demo and os.environ.get("ADMIN_TOKEN"):
        admin_token = os.environ["ADMIN_TOKEN"]
        if any(value and hmac.compare_digest(admin_token, value) for value in (token, control_token, notify_token, lookup_admin_token)):
            raise ValueError("Administrator token must be independent")
        from .admin import add_routes as add_admin_routes
        async def admin_state(request):
            response = await state(request.clone(rel_url=request.rel_url.with_query({}),headers={"Authorization": "Bearer " + token}))
            result=json.loads(response.text);result.update(device_commands.admin_snapshot())
            if photos:result['photo_frame']=photos.snapshot(admin=True)
            if media:result['call_media']=media.snapshot()
            if speech:
                speech.warm_partner=partner.snapshot() if partner else None
                result['announcements']=speech.snapshot()
            from .tablet import display_state
            result['display_preview']=display_state(result,device_commands.admin_snapshot())
            if partner: result['partner_settings'] = partner.admin_snapshot(result)
            return result
        add_admin_routes(app, admin_token, admin_state, actions, notifications, calendar, device_commands, partner=partner, photos=photos, media=media, speech=speech)
    if caller_book is not None:
        from .caller_review import add_routes
        add_routes(app, caller_book, lookup_admin_token, logos=logo_store)
        async def caller_book_lifetime(app):
            yield
            await logo_store.close()
            await caller_book.close()
        app.cleanup_ctx.append(caller_book_lifetime)

    if hasattr(source, "run"):
        async def transport_lifetime(app):
            task = asyncio.create_task(source.run())
            yield
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        app.cleanup_ctx.append(transport_lifetime)
    if actions is not None and hasattr(actions, "run"):
        async def actions_lifetime(app):
            task = asyncio.create_task(actions.run())
            yield
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            if hasattr(actions, "close"):
                await actions.close()
            if presence_provider is not None:
                await presence_provider.close()
        app.cleanup_ctx.append(actions_lifetime)
    if phonebook is not None:
        async def phonebook_lifetime(app):
            yield
            await phonebook.close()
        app.cleanup_ctx.append(phonebook_lifetime)
    if calendar is not None:
        async def calendar_lifetime(app):
            await calendar.start()
            yield
            await calendar.close()
        app.cleanup_ctx.append(calendar_lifetime)
    if weather is not None:
        async def weather_lifetime(app):
            try:
                await weather.start()
            except Exception:
                logging.getLogger(__name__).warning("Weather background service could not start")
            yield
            try:
                await weather.close()
            except Exception:
                logging.getLogger(__name__).warning("Weather background service could not close")
        app.cleanup_ctx.append(weather_lifetime)
    if ntfy_subscriber is not None:
        async def notifications_lifetime(app):
            try:
                await ntfy_subscriber.start()
            except Exception:
                logging.getLogger(__name__).warning("Notification subscription could not start")
            yield
            try:
                await ntfy_subscriber.close()
            except Exception:
                logging.getLogger(__name__).warning("Notification subscription could not close")
        app.cleanup_ctx.append(notifications_lifetime)
    return app


DEMO_CONFIG = {
    "own_extension": "100", "own_name": "Demo user",
    "team": [{"extension": "101", "name": "Alex"},
             {"extension": "102", "name": "Sam"},
             {"extension": "103", "name": "Jo"}],
    "queues": {"800": "Support"}, "trunk_dns": ["10000"],
    "priority_callers": ["+441632960002"], "priority_ddis": [],
    "priority_extensions": [], "contacts": {"+441632960001": "Demo caller"},
    "ddis": {"+441632960100": "Direct line"},
    "internal_extensions": {"100": "Demo user", "101": "Alex", "102": "Sam", "103": "Jo"},
}


class DemoSource:
    connected = True
    age_seconds = 0.0
    status = "demo"

    def __init__(self, config):
        self._config = config
        self._started = time.monotonic()

    @property
    def snapshot(self):
        config = self._config
        own = str(config["own_extension"])
        team = config.get("team", [])
        dns = [{"dn": own, "type": "Wextension", "devices": [{"dn": own}],
                "participants": []}]
        dns.extend({"dn": str(p["extension"]), "type": "Wextension",
                    "devices": [{"dn": str(p["extension"])}], "participants": []}
                   for p in team)

        def leg(dn, status, number, name, callid, internal=False, **extra):
            return dict({"id": callid, "callid": callid, "legid": callid,
                         "dn": dn, "status": status, "party_caller_id": number,
                         "party_caller_name": name,
                         "party_dn": number if internal else "10000",
                         "party_dn_type": "Wextension" if internal else "Wexternalline",
                         "_direction": "inbound"}, **extra)

        if team:
            dn = str(team[0]["extension"])
            dns[1]["participants"] = [leg(dn, "Connected", "+441632960001", "Demo customer", 1)]
        if len(team) > 1:
            dn = str(team[1]["extension"])
            dns[2]["participants"] = [leg(dn, "Hold", "+441632960003", "Demo supplier", 2)]
        scenario = int((time.monotonic() - self._started) / 8) % 5
        if scenario == 0:
            return dns
        queue = next(iter(config.get("queues", {})), "800")
        ddi = next(iter(config.get("ddis", {})), "+441632960100")
        if scenario == 1:
            dns[0]["participants"] = [leg(own, "Ringing", "+441632960001", "Demo DDI caller", 10,
                                                party_did=ddi)]
        elif scenario == 2:
            internal = str(team[-1]["extension"]) if team else "104"
            dns[0]["participants"] = [leg(own, "Ringing", internal, "Demo internal caller", 11,
                                                internal=True)]
        elif scenario == 3:
            dns[0]["participants"] = [leg(own, "Ringing", "+441632960001", "Demo queue caller", 12,
                                                referred_by_dn=queue, referred_by_type="Wqueue")]
        else:
            numbers = config.get("priority_callers", [])
            number = str(numbers[0]) if numbers else "+441632960002"
            dns[0]["participants"] = [leg(own, "Ringing", number, "Demo priority caller", 13)]
        return dns


def main(argv=None):
    parser = argparse.ArgumentParser(description="3CX state and own-extension controls for Tildagon")
    parser.add_argument("--config", default=None,
                        help="Bridge JSON file (otherwise BRIDGE_CONFIG_JSON, then config.json)")
    parser.add_argument("--demo", action="store_true", help="Cycle synthetic calls without connecting to a PBX")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args(argv)
    try:
        # An explicit file always wins. The environment option makes Docker /
        # Portainer deployment possible without a host-side configuration mount.
        # An invalid or empty environment value fails validation rather than
        # silently selecting a different configuration.
        if args.config is None and "BRIDGE_CONFIG_JSON" in os.environ:
            try:
                raw_config = json.loads(os.environ["BRIDGE_CONFIG_JSON"])
            except json.JSONDecodeError as exc:
                raise ValueError("BRIDGE_CONFIG_JSON must contain valid JSON") from exc
            config = validate_config(raw_config)
        else:
            config_path = args.config or "config.json"
            config = (load_config(config_path) if Path(config_path).is_file() or not args.demo
                      else DEMO_CONFIG)
        token = os.environ.get("BRIDGE_TOKEN") or None
        if args.demo:
            source = DemoSource(config)
        else:
            source = ThreeCXTransport(os.environ.get("PBX_URL", ""),
                                      os.environ.get("PBX_CLIENT_ID", ""),
                                      os.environ.get("PBX_CLIENT_SECRET", ""),
                                      refresh_seconds=config.get("refresh_interval_seconds", 2),
                                      token_format=os.environ.get("PBX_TOKEN_FORMAT", "multipart"))
        control_token = os.environ.get("BRIDGE_CONTROL_TOKEN") or None
        presence_provider = None
        if control_token and not args.demo:
            from .presence import presence_provider_from_env, PresenceError
            try:
                presence_provider = presence_provider_from_env(os.environ.get("PBX_URL", ""), config["own_extension"])
            except PresenceError:
                logging.getLogger(__name__).warning("Own presence needs a new login grant; call monitoring remains enabled")
        app = create_app(config, source, token=token, demo=args.demo,
                         control_token=control_token, presence_provider=presence_provider,
                         notify_token=os.environ.get("NOTIFY_TOKEN") or None)
    except (ValueError, OSError) as exc:
        # Validation exceptions are designed to describe fields, never their values.
        parser.error(str(exc))
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.demo:
        logging.getLogger(__name__).warning("DEMO MODE: all call activity is synthetic")
    web.run_app(app, host=args.host, port=args.port, access_log=None,
                print=lambda message: logging.getLogger(__name__).info("Bridge HTTP service started"))
