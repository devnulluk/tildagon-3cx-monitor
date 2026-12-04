import json
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch
from urllib.parse import parse_qs, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer, make_mocked_request

from bridge.oidc import SignIn, COOKIE, BINDING, digest
from bridge.admin import add_routes, DeviceCommands
from bridge.admin_page import PAGE
from bridge.caller_review import PAGE as REVIEW


class SignInTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.signin = SignIn('https://auth.example/application/o/spaceport/', 'client', 'secret', 'https://desk.example', 'captain')
        self.signin.metadata = dict(authorization_endpoint='https://auth.example/application/o/authorize/', token_endpoint='https://auth.example/application/o/token/')
        self.signin.discover = AsyncMock()
        self.private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        key = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.private.public_key()))
        key['kid'] = 'key'
        self.signin.keys = {'keys': [key]}

    def request(self, url, binding=None, session=None, method='GET', headers=None):
        hdrs = dict(headers or {})
        cookies = []
        if binding: cookies.append(BINDING+'='+binding)
        if session: cookies.append(COOKIE+'='+session)
        if cookies: hdrs['Cookie'] = '; '.join(cookies)
        return make_mocked_request(method, url, headers=hdrs)

    async def prepare(self, **claims):
        response = await self.signin.login(self.request('/admin?auth=login&next=/lookup'))
        query = parse_qs(urlsplit(response.location).query)
        self.assertEqual(query['scope'], ['openid profile'])
        self.assertEqual(query['code_challenge_method'], ['S256'])
        self.assertEqual(query['redirect_uri'], ['https://desk.example/admin'])
        self.assertNotIn('secret', response.location)
        binding = response.cookies[BINDING].value
        state = query['state'][0]
        item = self.signin.pending[digest(state)]
        self.assertNotEqual(query['code_challenge'][0], item['verifier'])
        now = int(time.time())
        payload = dict(iss=self.signin.issuer, aud='client', sub='user-1', nonce=query['nonce'][0], preferred_username='captain', iat=now, exp=now+1800)
        payload.update(claims)
        encoded = jwt.encode(payload, self.private, algorithm='RS256', headers={'kid': 'key'})
        self.signin._json = AsyncMock(return_value={'id_token': encoded})
        return state, binding

    async def test_login_pkce_cookie_session_and_replay(self):
        state, binding = await self.prepare()
        response = await self.signin.callback(self.request('/admin?code=test&state='+state, binding))
        self.assertEqual(response.location, '/lookup')
        cookie = response.cookies[COOKIE]
        self.assertTrue(cookie['secure']); self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Lax')
        self.assertTrue(self.signin.authenticated(self.request('/admin', session=cookie.value)))
        self.assertNotIn(cookie.value, self.signin.sessions)
        data = self.signin._json.call_args.args[1]
        self.assertEqual(data['client_secret'], 'secret')
        self.assertTrue(data['code_verifier'])
        self.assertEqual((await self.signin.callback(self.request('/admin?code=test&state='+state, binding))).status, 400)

    async def test_browser_binding_and_open_redirect(self):
        state, binding = await self.prepare()
        self.assertEqual((await self.signin.callback(self.request('/admin?code=test&state='+state, 'wrong'))).status, 400)
        self.signin._json.assert_not_called()
        response = await self.signin.login(self.request('/admin?auth=login&next=https://evil.example'))
        state2 = parse_qs(urlsplit(response.location).query)['state'][0]
        self.assertEqual(self.signin.pending[digest(state2)]['next'], '/admin')

    async def test_wrong_username_denied(self):
        state, binding = await self.prepare(preferred_username='other')
        response = await self.signin.callback(self.request('/admin?code=x&state='+state, binding))
        self.assertEqual(response.status, 403); self.assertFalse(self.signin.sessions)

    async def test_token_claims_must_validate(self):
        for changes in ({'nonce': 'wrong'}, {'aud': 'other'}, {'iss': 'https://evil.example/'}, {'exp': 1}, {'azp': 'other'}, {'sub': ''}):
            with self.subTest(changes=changes):
                state, binding = await self.prepare(**changes)
                with self.assertRaises((ValueError, jwt.PyJWTError)):
                    await self.signin.callback(self.request('/admin?code=x&state='+state, binding))
                self.assertFalse(self.signin.sessions)

    async def test_signature_not_just_claims(self):
        state, binding = await self.prepare()
        token = self.signin._json.return_value['id_token']
        payload = jwt.decode(token, options={'verify_signature': False})
        other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.signin._json.return_value = {'id_token': jwt.encode(payload, other, algorithm='RS256', headers={'kid': 'key'})}
        with self.assertRaises(jwt.InvalidSignatureError):
            await self.signin.callback(self.request('/admin?code=x&state='+state, binding))

    async def test_expiry_and_bounded_pending(self):
        self.signin.sessions[digest('session')] = {'expires': 1}
        self.assertFalse(self.signin.authenticated(self.request('/admin', session='session')))
        self.signin.pending = {str(i): {'expires': time.time()+300} for i in range(128)}
        self.assertEqual((await self.signin.login(self.request('/admin?auth=login'))).status, 429)

    async def test_middleware_preserves_devices_rejects_bearer_and_csrf(self):
        app = web.Application(middlewares=[self.signin.middleware('a'*40, 'b'*40)])
        async def state(request): return {'ok': True}
        add_routes(app, 'a'*40, state, None, None, None, DeviceCommands())
        async def device(request): return web.json_response({'authorization': request.headers.get('Authorization')})
        app.router.add_get('/v1/state', device)
        client = TestClient(TestServer(app)); await client.start_server()
        try:
            for headers in ({'Authorization': 'Bearer '+'a'*40, 'X-Spaceport-Admin': '1'}, {'X-Authentik-Username': 'captain'}):
                self.assertEqual((await client.get('/admin/api/state', headers=headers)).status, 401)
            self.signin.sessions[digest('test-session')] = {'expires': time.time()+300}
            headers = {'Cookie': COOKIE+'=test-session', 'X-Spaceport-Admin': '1'}
            self.assertEqual((await client.get('/admin/api/state', headers=headers)).status, 200)
            data = dict(device='waveshare', action='brightness', value=50)
            self.assertEqual((await client.post('/admin/api/device', json=data, headers=headers)).status, 403)
            self.assertEqual((await client.post('/admin/api/device', json=data, headers=dict(headers, Origin='https://evil.example'))).status, 403)
            self.assertEqual((await client.post('/admin/api/device', json=data, headers=dict(headers, Origin=self.signin.origin))).status, 202)
            self.assertEqual((await client.get('/admin/api/state', headers={'Cookie': COOKIE+'=test-session'})).status, 403)
            response = await client.get('/v1/state', headers={'Authorization': 'Bearer device'})
            self.assertEqual((await response.json())['authorization'], 'Bearer device')
            self.assertEqual((await client.post('/admin?auth=logout', headers=headers)).status, 403)
            self.assertEqual((await client.post('/admin?auth=logout', headers=dict(headers, Origin=self.signin.origin))).status, 200)
            self.assertEqual((await client.get('/admin/api/state', headers=headers)).status, 401)
        finally:
            await client.close()

    def test_render_removes_password_handlers_and_bearer(self):
        for page in (PAGE, REVIEW):
            text = self.signin.render(page, True, '/admin')
            self.assertIn('Sign in with Authentik', text)
            self.assertNotIn("$('loginForm').onsubmit", text)
            self.assertNotIn('id=password', text)
            self.assertNotIn('id="password"', text)
            self.assertNotIn('Authorization:', text)
            self.assertNotIn("message('Welcome aboard.')", text)
            self.assertIn('const signedIn=true', text)

    async def test_discovery_rejects_foreign_endpoints(self):
        self.signin.discover = SignIn.discover.__get__(self.signin)
        self.signin.metadata = None
        self.signin._json = AsyncMock(return_value=dict(issuer=self.signin.issuer,
            authorization_endpoint='https://evil.example/auth', token_endpoint='https://auth.example/token', jwks_uri='https://auth.example/keys'))
        with self.assertRaises(ValueError): await self.signin.discover()

    async def test_discovery_rejects_wrong_issuer(self):
        self.signin.discover = SignIn.discover.__get__(self.signin)
        self.signin.metadata = None
        self.signin._json = AsyncMock(return_value={'issuer': 'https://evil.example/'})
        with self.assertRaises(ValueError): await self.signin.discover()

    def test_partial_configuration_fails_closed(self):
        with patch.dict('os.environ', {'OIDC_ISSUER': 'https://auth.example/'}, clear=True):
            with self.assertRaises(ValueError): SignIn.from_env()

    async def test_private_backchannel_keeps_public_tls_identity(self):
        from types import SimpleNamespace
        self.signin.backchannel = 'https://tls-proxy:8443'
        response = SimpleNamespace(status=200, content=SimpleNamespace(read=AsyncMock(return_value=b'{"ok":true}')))
        context = AsyncMock()
        context.__aenter__.return_value = response
        get = Mock(return_value=context)
        self.signin.http = SimpleNamespace(get=get, post=get)
        result = await SignIn._json(self.signin, self.signin.issuer+'jwks/')
        self.assertEqual(result, {'ok': True})
        args, options = get.call_args
        self.assertEqual(args[0], 'https://tls-proxy:8443/application/o/spaceport/jwks/')
        self.assertEqual(options['server_hostname'], 'auth.example')
        self.assertEqual(options['headers'], {'Host': 'auth.example'})
        self.assertNotIn('ssl', options)
        self.assertFalse(options['allow_redirects'])
        with self.assertRaises(ValueError):
            await SignIn._json(self.signin, 'https://other.example/token', {'client_secret': 'secret'})

    def test_backchannel_rejects_insecure_or_ambiguous_origins(self):
        for value in ('http://proxy:8080', 'https://user:password@proxy', 'https://proxy/path', 'https://proxy?x=1'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                SignIn('https://auth.example/', 'id', 'secret', 'https://desk.example', 'captain', value)
