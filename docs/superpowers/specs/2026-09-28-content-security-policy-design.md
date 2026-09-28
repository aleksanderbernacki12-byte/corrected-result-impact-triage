# Content Security Policy — Design

Date: 2026-09-28
Status: approved
Builds on: the Caddy TLS proxy, which already sends HSTS, `X-Content-Type-Options`, `X-Frame-Options` and `Referrer-Policy`, but no CSP.

## Goal

A script injected into a page (XSS) does not run, and a page cannot send data or forms to another origin. This protects the sign-in, the session and the audit log during the pilot.

## Approach

**A strict, nonce-based CSP set in the Next.js proxy (`frontend/proxy.ts`).** Next.js puts inline scripts in every page to start React, so a CSP must either allow all inline scripts, which gives no XSS protection, or allow only Next.js's own scripts through a per-request nonce. Next.js reads the nonce from the request's `Content-Security-Policy` header and stamps it on its scripts during rendering.

A nonce needs every page to be rendered per request. They already are: the root layout reads the session to build the navigation.

Rejected alternatives:
- **A static CSP in Caddy with `script-src 'self' 'unsafe-inline'`:** simple, but an injected inline script still runs.
- **Report-only first:** logs violations without blocking, so it gives no protection until switched on. The browser dry run covers the same ground before release.

## Policy

Built by a pure function in `frontend/lib/csp.ts`:

```
default-src 'self';
script-src 'self' 'nonce-<nonce>' 'strict-dynamic';
style-src 'self' 'unsafe-inline';
img-src 'self' blob: data:;
font-src 'self';
connect-src 'self';
object-src 'none';
base-uri 'self';
form-action 'self';
frame-ancestors 'none';
upgrade-insecure-requests
```

- In development, `script-src` also gets `'unsafe-eval'` (React's debugging needs it) and `upgrade-insecure-requests` is left out (`next dev` serves plain HTTP).
- `style-src` allows inline styles. The UI library renders style attributes, and style injection is a far smaller risk than script injection.
- `form-action 'self'` covers server actions, so an injected form cannot post a password elsewhere.
- Fonts from `next/font` are self-hosted at build time, so `font-src 'self'` is enough.

## Proxy

- The proxy runs on every path except static files (`_next/static`, `_next/image`, `favicon.ico`).
- Each request gets a fresh nonce: base64 of a random UUID. The policy is set on both the forwarded request (where Next.js reads it) and the response.
- The sign-in redirect is unchanged: a request without the session cookie is redirected to `/login`, except `/login` and its sub-pages. They are now exempted in code rather than by the matcher, so they get the CSP too.

## Caddy

Unchanged. `X-Frame-Options DENY` and `nosniff` stay as defence for older browsers.

## Verification

- **Build output:** every page route is dynamic (`ƒ`). A static page would have no nonce and break.
- **Headers (curl through Caddy):** every page has the CSP, and the nonce differs between two requests.
- **Browser (Playwright), from a clean clone through Caddy with TLS:** listen for `securitypolicyviolation` events and console errors through the whole flow:
  - sign-in, two-factor enrolment and password change;
  - incident list, case list and case detail;
  - import through the server action;
  - CSV export;
  - audit log;
  - sign-out.

  Expected: zero violations, and every step works.
- **XSS probe:** insert `<img src=x onerror="window.__xss=1">` into a page. The handler must not run, and a violation event must fire. Revert-check: with the CSP header removed, the handler runs.

## Documentation

- README: one line in the deployment section on the CSP.
- `docs/GATE_34_REPORT.md`: an addendum line.
