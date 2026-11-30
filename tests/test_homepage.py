import json
import os
import unittest
from unittest.mock import patch, Mock, AsyncMock

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from bridge.homepage import summary, add_routes
from bridge.server import create_app, DEMO_CONFIG
from bridge.oidc import SignIn


class SummaryTests(unittest.TestCase):
    def test_aggregate_only_and_no_private_fields(self):
        state = {'connected': True, 'team': [
            {'state': 'busy', 'extension': '123', 'name': 'PRIVATE PERSON', 'calls': [{'peer_number': 'PRIVATE NUMBER'}]},
            {'state': 'ringing'}, {'state': 'idle'}],
            'calendar': {'events': [{'title': 'PRIVATE EVENT'}]}, 'controls': {'session_id': 'PRIVATE SESSION'},
            'notifications': [{'body': 'PRIVATE MESSAGE'}], 'token': 'PRIVATE TOKEN', 'own': {'presence': 'PRIVATE PRESENCE'}}
        reports = {'devices': {'spaceagon': {'online': True, 'age_seconds': 1, 'settings': {'private': 'PRIVATE SETTINGS'}},
                               'waveshare': {'online': False, 'age_seconds': 1, 'render_stalled': True}}}
        data = summary(state, reports, True)
        self.assertEqual(data, {'schema_version': 1, 'pbx': 'Online', 'spaceagon': 'Online', 'waveshare': 'Frozen',
            'busy': '1 / 3', 'team_busy': 1, 'team_ringing': 1, 'team_total': 3, 'counts_available': True})
        self.assertNotIn('PRIVATE', json.dumps(data))

    def test_unknown_counts_are_not_zero(self):
        for connected, states in ((False, ['busy']), (True, ['idle', 'unknown']), (True, [])):
            with self.subTest(connected=connected, states=states):
                data = summary({'connected': connected, 'team': [{'state': s} for s in states]}, {}, True)
                self.assertIsNone(data['team_busy']); self.assertIsNone(data['team_ringing'])
                self.assertEqual(data['busy'], 'Unknown'); self.assertFalse(data['counts_available'])

    def test_device_freshness_and_pbx_connection(self):
        data = summary({'connected': False}, {'devices': {'spaceagon': {'online': False, 'age_seconds': 40, 'render_stalled': True}}}, True)
        self.assertEqual(data['pbx'], 'Stale'); self.assertEqual(data['spaceagon'], 'Offline')
        self.assertEqual(data['waveshare'], 'Waiting')
        self.assertEqual(summary({}, {}, False)['pbx'], 'Offline')

    def test_invalid_tokens_are_rejected(self):
        for token in (None, 'short', 'x'*31, 'x'*40+' ', 'é'*40):
            with self.subTest(token_type=type(token).__name__), self.assertRaises(ValueError):
                add_routes(web.Application(), token, lambda: {})


class Source:
    snapshot = []
    connected = True
    age_seconds = 0.0
    status = 'live'


class HomepageTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.environment = patch.dict(os.environ, {'HOMEPAGE_TOKEN': 'h'*40}, clear=True)
        self.environment.start()
        self.source = Source()
        self.app = create_app(DEMO_CONFIG, self.source, token='d'*40, control_token='c'*40, notify_token='n'*40)
        self.client = TestClient(TestServer(self.app)); await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close(); self.environment.stop()

    async def test_independent_auth_read_only_no_cache(self):
        for headers in ({}, {'Authorization': 'Bearer wrong'}, {'Authorization': 'Bearer '+'d'*40}, {'X-API-Key': 'h'*40}):
            self.assertEqual((await self.client.get('/v1/homepage', headers=headers)).status, 401)
        response = await self.client.get('/v1/homepage', headers={'Authorization': 'Bearer '+'h'*40})
        self.assertEqual(response.status, 200)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertNotIn('Access-Control-Allow-Origin', response.headers)
        self.assertEqual((await response.json())['schema_version'], 1)
        self.assertEqual((await self.client.post('/v1/homepage', json={}, headers={'Authorization': 'Bearer '+'h'*40})).status, 405)
        self.assertEqual((await self.client.get('/v1/homepage', headers={'Authorization': 'Bearer '+'h'*40, 'Origin': 'https://homepage.example'})).status, 403)

    async def test_widget_cannot_read_or_control_other_apis(self):
        headers = {'Authorization': 'Bearer '+'h'*40, 'X-Spaceport-Admin': '1', 'X-Caller-Review': '1'}
        self.assertEqual((await self.client.get('/v1/state', headers=headers)).status, 401)
        for path in ('/v1/control/call', '/v1/control/dnd', '/v1/notify'):
            response = await self.client.post(path, json={}, headers=headers)
            self.assertEqual(response.status, 401)

    async def test_widget_does_not_trigger_provider_lookups(self):
        book = Mock(spec=['cached_contacts', 'cached_extensions', 'observe', 'observe_extensions', 'close'])
        book.cached_contacts.return_value = {}; book.cached_extensions.return_value = {}
        book.close = AsyncMock()
        client = TestClient(TestServer(create_app(DEMO_CONFIG, Source(), token='d'*40, phonebook=book)))
        await client.start_server()
        try:
            response = await client.get('/v1/homepage', headers={'Authorization': 'Bearer '+'h'*40})
            self.assertEqual(response.status, 200)
            for name in ('observe', 'observe_extensions', 'cached_contacts', 'cached_extensions'):
                getattr(book, name).assert_not_called()
        finally: await client.close()

    async def test_stale_source_is_not_reported_online(self):
        self.source.age_seconds = 999
        response = await self.client.get('/v1/homepage', headers={'Authorization': 'Bearer '+'h'*40})
        data = await response.json()
        self.assertEqual(data['pbx'], 'Stale'); self.assertEqual(data['busy'], 'Unknown')

    async def test_disabled_by_default(self):
        with patch.dict(os.environ, {'HOMEPAGE_TOKEN': ''}):
            client = TestClient(TestServer(create_app(DEMO_CONFIG, Source(), token='d'*40)))
            await client.start_server()
            try: self.assertEqual((await client.get('/v1/homepage')).status, 404)
            finally: await client.close()

    async def test_console_and_tablet_boundaries(self):
        with patch.dict(os.environ, {'ADMIN_TOKEN': 'a'*40, 'TABLET_TOKEN': 't'*40,
                                     'LOOKUP_ADMIN_TOKEN': 'r'*40, 'CALLER_BOOK_FILE': ':memory:'}):
            client = TestClient(TestServer(create_app(DEMO_CONFIG, Source(), token='d'*40)))
            await client.start_server()
            try:
                headers = {'Authorization': 'Bearer '+'h'*40, 'X-Spaceport-Admin': '1'}
                self.assertEqual((await client.get('/admin/api/state', headers=headers)).status, 401)
                self.assertEqual((await client.get('/tablet/api/state', headers=headers)).status, 401)
                self.assertEqual((await client.get('/lookup/api/status', headers=dict(headers, **{'X-Caller-Review': '1'}))).status, 401)
            finally: await client.close()

    async def test_cached_call_counts_and_device_reports(self):
        self.source.snapshot = [{'dn': str(member['extension']), 'type': 'Wextension', 'devices': [{}],
            'participants': [{'id': 1, 'callid': 1, 'status': 'Connected', 'party_dn': '90000',
                              'party_caller_id': 'PRIVATE NUMBER', 'party_caller_name': 'PRIVATE NAME'}] if index == 0 else []}
            for index, member in enumerate(DEMO_CONFIG['team'])]
        # Reports use the existing authenticated device route.
        response = await self.client.post('/v1/state', headers={'Authorization': 'Bearer '+'d'*40}, json={
            'device': 'waveshare', 'boot': 'test', 'seq': 1, 'settings': {'frame_counter': 1}})
        self.assertEqual(response.status, 200)
        response = await self.client.get('/v1/homepage', headers={'Authorization': 'Bearer '+'h'*40})
        data = await response.json()
        self.assertEqual(data['team_busy'], 1)
        self.assertEqual(data['team_ringing'], 0)
        self.assertEqual(data['busy'], '1 / '+str(len(DEMO_CONFIG['team'])))
        self.assertEqual(data['waveshare'], 'Online')
        self.assertNotIn('PRIVATE', json.dumps(data))

    async def test_oidc_does_not_redirect_widget_to_login(self):
        with patch.dict(os.environ, {'ADMIN_TOKEN': 'a'*40}):
            app = create_app(DEMO_CONFIG, Source(), token='d'*40)
            signin = SignIn('https://auth.example/application/o/test/', 'client', 'secret', 'https://broker.example', 'captain')
            app.middlewares.append(signin.middleware('a'*40, 'r'*40))
            client = TestClient(TestServer(app)); await client.start_server()
            try:
                self.assertEqual((await client.get('/v1/homepage', headers={'Authorization': 'Bearer '+'h'*40})).status, 200)
                self.assertEqual((await client.get('/admin/api/state', headers={'Authorization': 'Bearer '+'h'*40, 'X-Spaceport-Admin': '1'})).status, 401)
            finally: await client.close()

    def test_capability_reuse_fails_startup(self):
        for variable in ('BRIDGE_TOKEN', 'BRIDGE_CONTROL_TOKEN', 'NOTIFY_TOKEN', 'ADMIN_TOKEN', 'TABLET_TOKEN', 'LOOKUP_ADMIN_TOKEN'):
            with self.subTest(variable=variable), patch.dict(os.environ, {variable: 'h'*40}):
                kwargs = {'token': 'h'*40 if variable == 'BRIDGE_TOKEN' else 'd'*40,
                          'control_token': 'h'*40 if variable == 'BRIDGE_CONTROL_TOKEN' else 'c'*40,
                          'notify_token': 'h'*40 if variable == 'NOTIFY_TOKEN' else 'n'*40}
                with self.assertRaisesRegex(ValueError, 'Homepage capability must be independent'):
                    create_app(DEMO_CONFIG, Source(), **kwargs)
