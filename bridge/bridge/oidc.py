"""OIDC for human consoles only. Device capabilities never enter this middleware."""
import base64
import hashlib
import json
import logging
import os
import secrets
import time
from urllib.parse import urlencode, urlsplit

import aiohttp
from aiohttp import web
import jwt


COOKIE = '__Host-spaceport-session'
BINDING = '__Host-spaceport-login'


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class SignIn:
    def __init__(self, issuer, client_id, client_secret, origin, username, backchannel=''):
        self.issuer = issuer
        self.origin = origin
        self.redirect = origin + '/admin'
        self.client_id = client_id
        self.client_secret = client_secret
        self.username = username
        self.backchannel = backchannel
        for url in (issuer, origin):
            parsed = urlsplit(url)
            if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
                raise ValueError('OIDC URLs must use HTTPS without credentials or query strings')
        if urlsplit(origin).path or not issuer.endswith('/'):
            raise ValueError('OIDC origin must have no path; issuer must end with a slash')
        if not all(isinstance(v, str) and v for v in (client_id, client_secret, username)):
            raise ValueError('OIDC client and allowed username are required')
        if backchannel:
            parsed = urlsplit(backchannel)
            if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
                raise ValueError('OIDC backchannel must be an HTTPS origin without credentials or a path')
        self.pending = {}
        self.sessions = {}
        self.http = None
        self.metadata = None
        self.keys = None
        self.cached_at = 0
        self.last_key_refresh = 0

    @classmethod
    def from_env(cls):
        names = ('OIDC_ISSUER', 'OIDC_CLIENT_ID', 'OIDC_CLIENT_SECRET', 'OIDC_PUBLIC_ORIGIN', 'OIDC_ALLOWED_USERNAME')
        values = [os.environ.get(n, '') for n in names]
        if not any(values):
            return None
        if not all(values):
            raise ValueError('All five OIDC settings are required when sign-in is enabled')
        return cls(*values, backchannel=os.environ.get('OIDC_BACKCHANNEL_ORIGIN', ''))

    async def lifetime(self, app):
        self.http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12), trust_env=False)
        yield
        await self.http.close()
        self.pending.clear()
        self.sessions.clear()

    def _prune(self):
        now = time.time()
        for table in (self.pending, self.sessions):
            for key, item in list(table.items()):
                if item['expires'] <= now:
                    del table[key]

    def authenticated(self, request):
        self._prune()
        value = request.cookies.get(COOKIE, '')
        return bool(value and digest(value) in self.sessions)

    async def _json(self, url, data=None):
        method = self.http.post if data is not None else self.http.get
        options = {'data': data} if data is not None else {}
        if self.backchannel:
            public = urlsplit(self.issuer)
            target = urlsplit(url)
            if target.scheme != 'https' or target.netloc != public.netloc:
                raise ValueError('Backchannel is restricted to the configured issuer')
            # Keep the public Host, SNI and certificate name while connecting
            # through the existing private TLS proxy. Never disable verification.
            url = self.backchannel + target.path + ('?' + target.query if target.query else '')
            options.update(headers={'Host': public.netloc}, server_hostname=public.hostname)
        async with method(url, **options, allow_redirects=False) as response:
            if response.status != 200:
                raise ValueError('Identity provider request failed')
            raw = await response.content.read(262145)
            if len(raw) > 262144:
                raise ValueError('Identity response too large')
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise ValueError('Invalid identity response')
            return result

    async def discover(self, force_keys=False):
        now = time.monotonic()
        if self.metadata is None or now - self.cached_at > 3600:
            metadata = await self._json(self.issuer + '.well-known/openid-configuration')
            if metadata.get('issuer') != self.issuer:
                raise ValueError('Issuer mismatch')
            expected = urlsplit(self.issuer)
            for name in ('authorization_endpoint', 'token_endpoint', 'jwks_uri'):
                actual = urlsplit(metadata[name])
                if actual.scheme != 'https' or actual.netloc != expected.netloc or actual.username or actual.password or actual.fragment:
                    raise ValueError('Untrusted identity endpoint')
            self.metadata = metadata
            self.cached_at = now
            force_keys = True
        if self.keys is None or (force_keys and now - self.last_key_refresh > 30):
            self.keys = await self._json(self.metadata['jwks_uri'])
            self.last_key_refresh = now

    async def login(self, request):
        await self.discover()
        self._prune()
        if len(self.pending) >= 128:
            return web.Response(text='Please try signing in again shortly.', status=429)
        state, nonce, verifier, binding = (secrets.token_urlsafe(32) for _ in range(4))
        next_page = request.query.get('next', '/admin')
        if next_page not in ('/admin', '/lookup'):
            next_page = '/admin'
        self.pending[digest(state)] = dict(nonce=nonce, verifier=verifier, binding=digest(binding), next=next_page, expires=time.time()+300)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        response = web.HTTPFound(self.metadata['authorization_endpoint'] + '?' + urlencode(dict(
            client_id=self.client_id, redirect_uri=self.redirect, response_type='code', scope='openid profile',
            state=state, nonce=nonce, code_challenge=challenge, code_challenge_method='S256')))
        response.set_cookie(BINDING, binding, secure=True, httponly=True, samesite='Lax', max_age=300, path='/')
        return response

    async def callback(self, request):
        self._prune()
        state = request.query.get('state', '')
        item = self.pending.get(digest(state))
        binding = request.cookies.get(BINDING, '')
        if not item or not binding or not secrets.compare_digest(item['binding'], digest(binding)):
            return web.Response(text='Sign-in expired or belongs to another browser. Please start again.', status=400)
        del self.pending[digest(state)]
        if request.query.get('error') or not request.query.get('code'):
            return web.Response(text='Sign-in was not completed.', status=403)
        await self.discover()
        tokens = await self._json(self.metadata['token_endpoint'], dict(grant_type='authorization_code',
            code=request.query['code'], redirect_uri=self.redirect, client_id=self.client_id,
            client_secret=self.client_secret, code_verifier=item['verifier']))
        encoded = tokens.get('id_token', '')
        header = jwt.get_unverified_header(encoded)
        if header.get('alg') != 'RS256':
            raise ValueError('Unexpected signing algorithm')
        candidates = [k for k in self.keys.get('keys', []) if k.get('kid') == header.get('kid') and k.get('kty') == 'RSA' and k.get('use', 'sig') == 'sig']
        if len(candidates) != 1:
            await self.discover(force_keys=True)
            candidates = [k for k in self.keys.get('keys', []) if k.get('kid') == header.get('kid') and k.get('kty') == 'RSA' and k.get('use', 'sig') == 'sig']
        if len(candidates) != 1:
            raise ValueError('Unknown signing key')
        key = jwt.PyJWK.from_dict(candidates[0], algorithm='RS256').key
        claims = jwt.decode(encoded, key, algorithms=['RS256'], audience=self.client_id, issuer=self.issuer,
            options={'require': ['exp', 'iat', 'iss', 'aud', 'sub', 'nonce', 'preferred_username']}, leeway=15)
        if not isinstance(claims['sub'], str) or not claims['sub'] or claims['nonce'] != item['nonce']:
            raise ValueError('Invalid identity claims')
        if claims.get('azp', self.client_id) != self.client_id:
            raise ValueError('Invalid authorized party')
        if claims['preferred_username'] != self.username:
            logging.getLogger(__name__).warning('OIDC callback rejected: account_not_allowed')
            return web.Response(text='This account is not allowed to access Spaceport.', status=403)
        if len(self.sessions) >= 128:
            return web.Response(text='Too many active sessions. Please try again later.', status=429)
        session = secrets.token_urlsafe(32)
        expires = min(time.time()+3600, claims['exp'])
        if expires <= time.time():
            raise ValueError('Identity token expired')
        self.sessions.pop(digest(request.cookies.get(COOKIE, '')), None)
        self.sessions[digest(session)] = dict(expires=expires, subject=claims['sub'])
        response = web.HTTPFound(item['next'])
        response.set_cookie(COOKIE, session, secure=True, httponly=True, samesite='Lax', max_age=int(expires-time.time()), path='/')
        response.del_cookie(BINDING, path='/', secure=True, httponly=True, samesite='Lax')
        return response

    def render(self, text, authenticated, path):
        """Reuse existing dashboard controls; no administrator token reaches a browser."""
        import re
        text = text.replace('The number book retains its separate review password.', 'Your Authentik session also unlocks the number book.')
        login = '<section id="login" class="panel"><h2>Welcome aboard</h2><p>Sign in with your authorised Authentik account.</p><a href="/admin?auth=login&amp;next=' + path + '">Sign in with Authentik →</a></section>'
        text = re.sub(r'<section id=["\']?login["\']?\s[^>]*>.*?</section>', lambda _: login, text, count=1, flags=re.S)
        # Legacy form no longer exists; replace its event handler before script runs.
        text = re.sub(r"\$\('loginForm'\)\.onsubmit=.*?\}\};(?=\$\('refresh'\)|\s*\$\('lock'\))", '', text, count=1, flags=re.S)
        boot = '''<script>
const signedIn=AUTHENTICATED;
$('lock').textContent='Sign out';
$('lock').onclick=async()=>{await fetch('/admin?auth=logout',{method:'POST',headers:{'X-Spaceport-Admin':'1'}});location.replace(location.pathname)};
if(signedIn){token='session';refresh().then(()=>{$('login').classList.add('hidden');$('app').classList.remove('hidden');$('lock').classList.remove('hidden')}).catch(()=>{location.replace(location.pathname)})}
</script>'''.replace('AUTHENTICATED', 'true' if authenticated else 'false')
        # Cookies carry the session; remove fake bearer text from requests entirely.
        text = text.replace("Authorization:'Bearer '+token,", '').replace('Authorization: "Bearer " + token,', '')
        text = text.replace("if(!r.ok)throw Error", "if(r.status===401){location.replace(location.pathname);throw Error('Please sign in again.')}if(!r.ok)throw Error")
        return text.replace('</html>', boot + '</html>')

    def middleware(self, admin_token, review_token):
        @web.middleware
        async def protect(request, handler):
            path = request.path
            if path not in ('/admin', '/admin/', '/lookup', '/lookup/') and not path.startswith(('/admin/api/', '/lookup/api/')):
                return await handler(request)
            if path in ('/admin', '/admin/') and ('auth' in request.query or 'code' in request.query or 'state' in request.query):
                try:
                    if request.method == 'GET' and request.query.get('auth') == 'login':
                        return await self.login(request)
                    if request.method == 'POST' and request.query.get('auth') == 'logout':
                        if request.headers.get('Origin') != self.origin or request.headers.get('X-Spaceport-Admin') != '1':
                            return web.json_response({'error': 'invalid_origin'}, status=403)
                        self.sessions.pop(digest(request.cookies.get(COOKIE, '')), None)
                        response = web.json_response({'signed_out': True})
                        response.del_cookie(COOKIE, path='/', secure=True, httponly=True, samesite='Lax')
                        return response
                    if request.method == 'GET':
                        return await self.callback(request)
                    return web.Response(status=405)
                except (ValueError, KeyError, TypeError, jwt.PyJWTError, aiohttp.ClientError, TimeoutError):
                    logging.getLogger(__name__).warning('OIDC callback rejected: verification_failed')
                    return web.Response(text='Sign-in could not be verified. Please start again.', status=502)
            authenticated = self.authenticated(request)
            if '/api/' in path:
                if not authenticated:
                    return web.json_response({'error': 'sign_in_required'}, status=401)
                if request.method not in ('GET', 'HEAD') and request.headers.get('Origin') != self.origin:
                    return web.json_response({'error': 'invalid_origin'}, status=403)
                token = admin_token if path.startswith('/admin/') else review_token
                headers = request.headers.copy()
                headers['Authorization'] = 'Bearer ' + (token or '')
                return await handler(request.clone(headers=headers))
            response = await handler(request)
            if response.status == 200 and response.content_type == 'text/html':
                response.text = self.render(response.text, authenticated, '/lookup' if path.startswith('/lookup') else '/admin')
            return response
        return protect
