# Authentication security

## Local and production settings

Copy `.env.example` to `.env` for local development and replace its placeholders with local values. `.env` is ignored by Git. Use `DJANGO_ENV=development` for the local HTTP workflow; QA uses `DJANGO_ENV=qa` and validates its isolated database name. If `DJANGO_SECRET_KEY` is omitted while `DJANGO_DEBUG=True`, Django starts with a newly generated ephemeral development key and warns; this is convenient for an unconfigured checkout but invalidates signed sessions/tokens on each process restart. Set a stable local key in `.env` for normal development.

Production must explicitly set `DJANGO_ENV=production`, `DJANGO_DEBUG=False`, a secret key of at least 50 characters, and explicit `DJANGO_ALLOWED_HOSTS` values. Startup rejects missing/weak keys, missing hosts, wildcard hosts, loopback/localhost hosts, and selecting `.env.qa`. Use deployment hostnames, never the placeholders in `.env.example`. Production cannot turn off secure session, CSRF, or refresh-token cookies. HTTPS redirect defaults on in production; local HTTP development remains unchanged.

For production, set `CORS_ALLOWED_ORIGINS` and `CSRF_TRUSTED_ORIGINS` to exact HTTPS browser origins. Use `SameSite=Lax` for a same-site frontend/API deployment. A cross-site deployment requires `SameSite=None`, HTTPS, secure cookies, exact CORS origins with credentials, and matching CSRF trusted origins; browser third-party-cookie policies can still block it.

### HTTPS, proxy, and HSTS deployment checklist

- Django redirects HTTP to HTTPS by default in production (`SECURE_SSL_REDIRECT=True`). If Django directly receives HTTPS, no forwarded-protocol setting is needed.
- If TLS terminates at a reverse proxy, set `DJANGO_TRUST_PROXY_SSL_HEADER=True` only after configuring that proxy to overwrite `X-Forwarded-Proto` on every request. Django then trusts that header to identify HTTPS. Never enable this setting when clients can pass the header through unchanged.
- If the edge proxy itself performs HTTP-to-HTTPS redirects and sends HTTP from the proxy to Django, either configure the trusted overwritten HTTPS header as above or set `SECURE_SSL_REDIRECT=False` and verify the edge redirect. Do not enable both redirect layers without confirming that the proxy signals HTTPS, or a redirect loop can result.
- HSTS is deliberately disabled by default (`SECURE_HSTS_SECONDS=0`). Enable it only after HTTPS works throughout the deployment. Start with a cautious duration, then increase after verification. `SECURE_HSTS_INCLUDE_SUBDOMAINS` and `SECURE_HSTS_PRELOAD` default to false; enable them only after separately confirming all affected subdomains and preload requirements.
- Before rollout, run `python manage.py check --deploy` with the actual production environment. Django will continue to warn about HSTS until a nonzero `SECURE_HSTS_SECONDS` is intentionally configured.

Do not commit `.env`, QA credentials, production environment files, or actual secret values.

## Login throttling

The login endpoint applies DRF `ScopedRateThrottle` using `LOGIN_RATE_LIMIT`, default `5/minute`, keyed by anonymous client IP. Invalid usernames and inactive accounts receive the same generic 401 response. Exceeding the rate returns 429. DRF throttling is application-level and its cache counter is not a substitute for robust distributed abuse prevention; production reverse-proxy/WAF limits remain a deployment task.

The application currently uses Django's default local-memory cache. Counters are process-local and reset on restart, so the login throttle is not shared across multiple workers or hosts. Step 46 should add an Nginx `limit_req` rule scoped to `/api/v1/auth/login/` (with a deliberate burst and 429 policy) while retaining the Django throttle. Configure Nginx to replace, not append or trust client-supplied, forwarding headers. Do not enable `SECURE_PROXY_SSL_HEADER` until `X-Forwarded-Proto` is overwritten at that trusted edge.

## Browser token lifecycle

- Login: `GET /api/v1/auth/csrf/`, then CSRF-protected `POST /api/v1/auth/login/`. The response contains an access token only; the refresh token is an HTTP-only cookie scoped to `/api/v1/auth/`.
- API access: React keeps the 15-minute access token in memory. It is never written to localStorage or sessionStorage.
- Refresh: after a protected API 401, the Axios client shares one in-flight CSRF-protected `POST /api/v1/auth/refresh/`, attaches the new access token and retries the failed request once. A failed refresh clears in-memory state and redirects to login. Refresh tokens rotate and the prior token is blacklisted.
- Logout: CSRF-protected `POST /api/v1/auth/logout/` blacklists the refresh token and clears the cookie. The UI clears the in-memory access token even if the network is unavailable.

The blacklist app requires additive `token_blacklist_*` tables. These tables support outstanding/blacklisted refresh tokens only and do not alter property-management records. Blacklisting a refresh token does **not** immediately invalidate an already issued access token; access tokens remain valid until their short expiry (15 minutes).

## CSRF, cookies, and origins

The readable `csrftoken` cookie is not an authentication token. The browser sends its value in `X-CSRFToken` for login, refresh, and logout. The refresh cookie is HTTP-only, uses the configured SameSite policy, and is Secure when `AUTH_COOKIE_SECURE=True` (the default when debug is off). CORS credentials are enabled only for origins in `CORS_ALLOWED_ORIGINS`; configure exact origins for deployment.

## Role experience

The frontend directs administrators, owners, and property managers to the dashboard. Tenant-only users land on Rent & Payments. Role guards and navigation reduce accidental access to manager pages; backend permissions and property/tenant scoping remain authoritative.
