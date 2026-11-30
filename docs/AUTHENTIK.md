# Authentik sign-in

The broker supports OpenID Connect for Mission Control (`/admin`) and the number book (`/lookup`). One named account can use both. Device, notification and tablet capabilities remain separate and never redirect into a human sign-in flow.

## Provider

Create an Authentik application with slug `spaceport` and an OAuth2/OpenID provider:

- Confidential client, authorization code grant, strict redirect URI `https://broker.example/admin`.
- Select an RSA signing certificate. The broker accepts RS256 only; the certificate used for token signing is separate from HTTPS certificate validation.
- Select the `openid` and `profile` scope mappings, and include claims in the ID token. No offline access or administrator API scopes are needed.
- Bind application access to the single intended user. Do not grant a broad group. Also set the exact same username in the broker allowlist.
- Set a suitable token lifetime (for example one hour). Broker sessions never last longer than the ID token, or one hour, whichever is shorter.
- Optional application launch URL: `https://broker.example/admin`.

## Broker environment

Keep the existing independent `ADMIN_TOKEN` and `LOOKUP_ADMIN_TOKEN` configured server-side. Add these five variables to the Docker service, using the actual discovery issuer and generated provider credentials:

```dotenv
OIDC_ISSUER=https://auth.example/application/o/spaceport/
OIDC_CLIENT_ID=generated-client-id
OIDC_CLIENT_SECRET=generated-client-secret
OIDC_PUBLIC_ORIGIN=https://broker.example
OIDC_ALLOWED_USERNAME=your-username
```

All five are required together. Partial configuration prevents startup. Credentials belong in private service configuration, never in the repository or a device configuration file.

When the issuer hostname is private and does not resolve inside Docker, optionally set `OIDC_BACKCHANNEL_ORIGIN=https://your-internal-tls-proxy:8443`. Only the server's discovery, token exchange and signing-key requests use it. Public browser URLs and issuer checks remain unchanged. Requests retain the public Host header and TLS SNI, and verify the certificate against the public issuer hostname. Plain HTTP and disabled certificate verification are not supported. Permit only the broker's stable source address in that private proxy's access policy; do not open the whole Docker subnet.

Only the existing `/admin` path is needed for login, callback and local sign-out; these use query parameters. A proxy must preserve query strings and cookies. Public API paths and device authorization headers are unchanged. Authentik discovery and its token/JWKS endpoints must be reachable by the Docker host with valid HTTPS certificates.

## Behaviour and security

Choose **Sign in with Authentik** on either console. Both share a secure, HttpOnly, SameSite=Lax session cookie. No administrator token or OIDC secret reaches browser JavaScript. Sign out closes this broker session; it deliberately leaves other Authentik applications signed in. Multiple tabs share the session. Broker restart clears sessions and requires another sign-in.

Authorization uses PKCE S256, a browser-bound single-use state, nonce and server-side code exchange. The broker checks the token signature, fixed algorithm, exact issuer, audience, expiry, subject and exact allowed username. Proxy identity headers are not accepted. In OIDC mode the old human bearer passwords cannot bypass sign-in. State and sessions are bounded and expire; no refresh tokens are stored.

Mutating console requests require both an exact public Origin and an explicit capability header. The device APIs retain their existing bearer requirements. Keep TLS validation enabled and never log callback query strings or tokens at the proxy. Broker access logging is disabled.

Disabling all five OIDC variables deliberately restores the previous password-based consoles, using the existing administrator capabilities. This is an operator recovery action, not a browser-accessible bypass. Back up the service environment and compose file before deploying; leave persistent volumes intact.

Tests cover PKCE, state replay and browser binding, claim/signature failures, username restriction, session expiry, Origin checks, spoofed identity headers, old human bearer rejection, local logout and unchanged device authentication.
