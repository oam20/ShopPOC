# ADR-005: JWT in HttpOnly cookies with refresh-token rotation

**Status:** Accepted
**Date:** 2026-11-27
**Deciders:** Om
**Related:** architecture.md (section 8 Cross-cutting), database-design.md (section 5.1), deployment.md (sections 7, 10.1, 11)

## Context
The Next.js frontend and the FastAPI backend need authenticated sessions for customers and admins. Tokens stored in JavaScript-readable places (localStorage) are exposed to XSS theft. Stateless access tokens keep the API horizontally scalable, but long-lived tokens are dangerous if stolen, and we need the ability to revoke sessions.

## Options considered
1. **JWT in localStorage**, sent as a Bearer header.
2. **Server-side sessions** (session id cookie, session data in Redis/DB).
3. **Short-lived JWT access token + rotating refresh token, both in HttpOnly cookies.**

| Criterion | localStorage JWT | Server sessions | JWT + rotating refresh (cookies) |
|---|---|---|---|
| XSS token theft resistance | Poor | Good | Good |
| CSRF exposure | None | Needs protection | Needs protection |
| Stateless API scaling | Yes | Needs shared store | Yes (access token) |
| Revocation | Hard | Easy | Good (refresh tokens in DB) |
| Complexity | Low | Medium | Medium |

## Decision
We will use a **short-lived JWT access token (15 minutes)** and a **rotating refresh token (14 days)**, both delivered as **HttpOnly, Secure, SameSite cookies**. Refresh tokens are stored **hashed** in the database, grouped in rotation families, and revoked on reuse detection. Roles (`customer`, `admin`) are embedded in the access token and re-checked server-side for sensitive actions.

## Consequences
**Positive**
- JavaScript cannot read tokens, which greatly reduces XSS impact.
- API stays stateless for normal requests; revocation is possible via refresh tokens.
- Token theft has a bounded window (access token) and is detectable (refresh reuse).

**Negative / trade-offs accepted**
- Cookie auth requires CSRF protection and careful CORS/cookie-domain configuration.
- Refresh logic adds complexity on the frontend and backend.
- Role changes take effect only after the access token expires (up to 15 minutes), unless the API rechecks the user for sensitive operations.

**Risks and mitigations**
- *CSRF:* SameSite=Lax plus a required custom header (or double-submit token) on state-changing requests.
- *Refresh token replay:* rotation with family revocation on reuse.
- *Cross-origin cookie problems:* default to a **single origin** by proxying `/api/*` through the web domain (Next.js rewrites or the reverse proxy). If separate subdomains are used instead, set `COOKIE_DOMAIN` to the shared parent domain.

## Implementation rules
- [ ] Access token: JWT, **15 min** TTL (`ACCESS_TOKEN_TTL_MIN`), signed with a secret/key from the secret store; claims: `sub`, `role`, `exp`, `iat`, `jti`.
- [ ] Refresh token: opaque random value (at least 256 bits), **14 days** TTL (`REFRESH_TOKEN_TTL_DAYS`); store only its **hash** in `refresh_tokens` with `family_id`.
- [ ] Cookie attributes: `HttpOnly`, `Secure` (true outside local), `SameSite=Lax`, `Path` scoped (refresh cookie limited to the refresh endpoint path), and `Domain` only if separate subdomains are used.
- [ ] Rotation: every `POST /auth/refresh` issues a new refresh token, marks the old one revoked, and sets `replaced_by_id`.
- [ ] Reuse detection: presenting an already-revoked refresh token revokes the **entire family** and forces re-login.
- [ ] `POST /auth/logout` revokes the current refresh token (and optionally the family) and clears both cookies.
- [ ] Passwords hashed with **Argon2id**; never logged; enforce a minimum length.
- [ ] Rate-limit `/auth/*` (per IP and per account) and add progressive backoff on failed logins.
- [ ] CSRF: require a custom header (e.g. `X-Requested-With` or `X-CSRF-Token`) on all non-GET requests; reject otherwise. The Stripe webhook endpoint is exempt (it uses signature verification).
- [ ] Authorisation: role guard dependencies (`require_role("admin")`) plus ownership checks (a user may only access their own orders, addresses, and cart).
- [ ] Admin endpoints re-load the user from the database to confirm `is_active` and role.
- [ ] Frontend never stores tokens in localStorage, sessionStorage, or JS-readable cookies; the API client sends `credentials: "include"`.
- [ ] CORS: explicit allow-list from `CORS_ALLOWED_ORIGINS`; credentials allowed only for the web origin.
- [ ] Clean up expired refresh and reset tokens in a daily worker job.

## Revisit when
- Adding social login/SSO (introduce an identity provider and map to local users).
- Supporting native mobile apps (consider Bearer tokens with secure device storage).
- Needing instant role revocation (shorten TTL or add an access-token denylist).
