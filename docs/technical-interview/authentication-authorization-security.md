# Authentication, authorization and security controls

![Authentication and authorization flow](./authentication-security-flow.svg)

## Authentication flow

1. React calls `GET /api/v1/auth/csrf/` to initialize the readable CSRF cookie.
2. Login sends credentials to the CSRF-protected login endpoint. The response returns a short-lived access token; the refresh token is stored in an HTTP-only cookie scoped to `/api/v1/auth/`.
3. Axios keeps the access token in memory and attaches `Authorization: Bearer <token>` to API requests. It does not store JWT access tokens in localStorage or sessionStorage.
4. When an API request receives a 401, Axios performs one shared CSRF-protected refresh request. Refresh tokens rotate and the previous token is blacklisted.
5. Logout blacklists the refresh token, clears the cookie server-side and clears the in-memory access token.

The access-token lifetime is 15 minutes and the refresh-token lifetime is one day. A blacklisted refresh token does not revoke an already-issued access token early; the short access lifetime is the accepted boundary.

## Authorization layers

Authorization is deliberately layered:

| Layer | Control | Interview explanation |
| --- | --- | --- |
| Authentication | DRF SimpleJWT | Every protected API request must identify a user |
| Route permission | DRF permission classes | Role-specific actions, such as management writes or tenant discovery, are allowed only to the right groups |
| Queryset scope | Viewset `get_queryset()` | Owners and managers see only their property scope; tenants see their linked records |
| Object permission | Object-level permission classes | Direct IDs are checked against ownership, assignment or tenant linkage |
| Serializer validation | Read-only/server-managed fields | Identity, owner, recorded-by and financial totals are not trusted from clients |
| Service transaction | Atomic workflows and row locks | Authorization and state validation are repeated around side effects |
| Database | Constraints and protected relationships | Races or alternative write paths cannot violate core invariants |
| Frontend | Protected routes and role-aware navigation | Improves UX; it is never treated as the security boundary |

## Role model

- Administrators have management access across authorized properties.
- Owners can manage records for properties they own.
- Property Managers can manage records for properties assigned to them.
- Tenants can read their own lease, rent, deposit, invoice, receipt and maintenance records; they can create maintenance requests for their permitted lease/unit where allowed.
- Tenant listing discovery is a separate read-only endpoint. It returns only published listings for available units in active properties and exposes advertised fields, not owner details, notes or financial metadata.

## CSRF and cookie controls

- CSRF middleware remains enabled.
- Login, refresh and logout require CSRF validation.
- Refresh cookies are HTTP-only, path-scoped and SameSite-controlled.
- Production defaults require secure session, CSRF and refresh cookies.
- CORS and CSRF trusted origins are explicit environment lists, not arbitrary origins.
- Nginx overwrites `X-Forwarded-Proto`; Django trusts it only when explicitly configured for that trusted proxy.

## Input and data protection

- DRF serializers validate dates, statuses, amounts, relationships and controlled transitions.
- Financial amounts use `DecimalField`, positive/non-negative constraints and server-side calculations.
- PDF values are escaped before ReportLab XML parsing.
- CSV export values are protected against spreadsheet formula injection.
- API PDF downloads are authenticated and object-scoped; tokens are never put in URLs.
- Read-only financial history cannot be edited or deleted through normal API/admin flows.

## Abuse and deployment controls

- Login has a Django throttle of `5/minute`.
- The prepared Nginx configuration adds a second login rate limit and forwards only through the private Gunicorn listener.
- Production rejects debug mode, weak or placeholder secrets, wildcard hosts, localhost hosts and accidental QA database selection.
- HSTS is deliberately delayed until HTTPS has been verified. HTTP redirects to HTTPS in production.
- Gunicorn runs under a dedicated non-root service account with systemd sandboxing options.
- PostgreSQL is intended to be private, with a restricted application role and operator-controlled encrypted backups.

## Security caveats to state honestly

- The Nginx template, TLS certificates, systemd unit and firewall need validation on the actual Linux VPS.
- The current login throttle uses local-memory cache; multi-worker or multi-host deployments should add an edge/shared rate-limit strategy.
- HSTS remains disabled until deployment verification.
- The access token can remain valid until its short expiry after logout; refresh-token rotation and blacklisting prevent continued refresh.
- A complete online dependency audit was unavailable in the development environment because the npm registry certificate chain could not be verified. No TLS checks were disabled.

## A concise security answer

“I use defense in depth. JWT authenticates the API, refresh tokens are rotated in HTTP-only cookies, CSRF protects cookie-authenticated operations, and access tokens stay in memory. DRF permissions, scoped querysets and object checks enforce role and property boundaries. Serializers reject client-controlled identity and financial fields. Atomic services, row locks and PostgreSQL constraints protect state transitions. Nginx adds HTTPS, private proxying, headers and login throttling. The remaining deployment-specific controls are TLS, HSTS activation after verification, shared rate limiting and a trusted dependency audit.”
