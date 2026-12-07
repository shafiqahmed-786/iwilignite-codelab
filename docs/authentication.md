# Authentication

## Implemented and tested
- Email/password registration, email verification (single-use hashed
  tokens, 48h), login, logout, logout-all, session listing/revocation.
- **Argon2id** password hashing (argon2-cffi; cost env-tunable, OWASP
  defaults). Plaintext never stored or logged.
- **Access tokens**: JWT HS256, 15 min default, kept in frontend memory
  only — never localStorage.
- **Refresh tokens**: opaque, hashed at rest, HttpOnly cookie
  (`codelab_refresh`, path `/api/auth`, Secure via `COOKIE_SECURE`,
  SameSite via `COOKIE_SAMESITE`), **rotated on every use** with
  **reuse detection** — replaying a rotated token revokes the family.
- **CSRF**: double-submit (`codelab_csrf` cookie + `X-CSRF-Token` header)
  on cookie-authenticated refresh/logout.
- Password reset (single-use, 2h, revokes all sessions), change
  password, account deactivation, **lockout** after
  `MAX_LOGIN_FAILURES` (default 5) for `LOCKOUT_MINUTES` (default 15).
- Unique normalized emails; unverified accounts cannot log in when
  `REQUIRE_EMAIL_VERIFICATION=true` (default).
- Google OAuth authorization-code flow (state cookie, JWKS-verified
  id_token) enabled only with `GOOGLE_CLIENT_ID/SECRET/REDIRECT_URI`.
  Implemented but **not live-tested** (no Google credentials here).

## Configuration
`JWT_SECRET` (required in production), `ACCESS_TOKEN_MINUTES`,
`REFRESH_TOKEN_DAYS`, `COOKIE_SECURE`, `COOKIE_SAMESITE`,
`EXPOSE_DEV_TOKENS` (dev/test only — returns verify/reset/invite tokens
in responses; local development uses `EMAIL_MODE=local` with Mailpit, and
production delivers via `EMAIL_MODE=smtp` with `SMTP_HOST/PORT/USER/PASSWORD/FROM/TLS/SSL`).

## Roles (RBAC, deny-by-default, enforced in API dependencies)
`super_admin` (platform) > `tenant_admin` > `assessment_manager` >
`evaluator` > `candidate`. Frontend visibility is never the boundary.

## R1: cross-site deployment (Vercel frontend + separate backend)
Default architecture is a same-origin BFF: the browser only talks to
the frontend origin; Next.js `app/api/[...path]` proxies server-side to
`BACKEND_INTERNAL_URL`. Refresh cookie is first-party HttpOnly.
CSRF token is bound to the refresh session (hash on session row),
issued in login/refresh JSON, held in frontend memory, sent as
`X-CSRF-Token`; cross-session tokens are rejected. Backend validates
Origin against exact `CORS_ORIGINS` allowlist (wildcard forbidden) for
state-changing requests. Alternative: same-site app.example.com +
api.example.com with NEXT_PUBLIC_API_URL set. Direct cross-site
vercel.app -> onrender.com cookies are NOT relied upon.
