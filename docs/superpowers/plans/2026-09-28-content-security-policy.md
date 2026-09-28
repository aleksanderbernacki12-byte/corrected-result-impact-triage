# Content Security Policy Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A strict, nonce-based Content Security Policy on every page, so an injected script does not run and no page can send data or forms to another origin.

**Architecture:** `frontend/lib/csp.ts` builds the policy string. `frontend/proxy.ts` generates a nonce per request, sets the policy on the forwarded request (Next.js reads the nonce from it and stamps its own scripts) and on the response, and keeps the existing sign-in redirect. Caddy is unchanged.

**Tech Stack:** Next.js 16 App Router (`proxy.ts` convention), TypeScript strict, Caddy 2, Playwright for verification.

Spec: `docs/superpowers/specs/2026-09-28-content-security-policy-design.md`

The frontend has no unit-test runner; correctness is checked with `tsc`, lint, the production build's route table and the browser dry run in Task 3. Work on a branch: `git checkout -b content-security-policy`.

---

### Task 1: Policy builder and proxy

**Files:**
- Create: `frontend/lib/csp.ts`
- Modify: `frontend/proxy.ts`

- [ ] **Step 1: Policy builder**

`frontend/lib/csp.ts`:

```ts
// Next.js stamps this nonce on its own inline scripts while rendering, so any
// script without it - an injected one - is refused. Every page must render per
// request for that to work; the root layout reads the session, so they do.
export function buildContentSecurityPolicy(nonce: string, isDevelopment: boolean): string {
  const directives = [
    "default-src 'self'",
    // React's debugging needs eval in development only.
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${isDevelopment ? " 'unsafe-eval'" : ""}`,
    // The UI library renders style attributes; style injection is a far smaller risk than script injection.
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' blob: data:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ];
  // next dev serves plain HTTP.
  if (!isDevelopment) directives.push("upgrade-insecure-requests");
  return directives.join("; ");
}
```

- [ ] **Step 2: Proxy**

Replace `frontend/proxy.ts` with:

```ts
import { NextResponse, type NextRequest } from "next/server";
import { buildContentSecurityPolicy } from "@/lib/csp";
import { SESSION_COOKIE } from "@/lib/sessionCookie";

// The redirect only spares a signed-out visitor a broken page. The backend
// checks the session on every call; this never grants anything.
export function proxy(request: NextRequest) {
  const isSignInPage = request.nextUrl.pathname === "/login" || request.nextUrl.pathname.startsWith("/login/");
  if (!isSignInPage && !request.cookies.has(SESSION_COOKIE)) {
    return NextResponse.redirect(new URL("/login", request.url));
  }

  const nonce = Buffer.from(crypto.randomUUID()).toString("base64");
  const contentSecurityPolicy = buildContentSecurityPolicy(nonce, process.env.NODE_ENV === "development");

  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("Content-Security-Policy", contentSecurityPolicy);
  const response = NextResponse.next({ request: { headers: requestHeaders } });
  response.headers.set("Content-Security-Policy", contentSecurityPolicy);
  return response;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
```

The old matcher skipped every path starting with `login`; the new one runs on the sign-in pages too (so they get the policy) and exempts them from the redirect in code.

- [ ] **Step 3: Type check, lint, build**

Run: `cd frontend && npx tsc --noEmit && npm run lint && npm run build`
Expected: no errors. In the build's route table every page route (`/`, `/login`, `/login/mfa`, `/login/password`, `/dashboard`, `/audit`, `/incidents/...`) is marked `ƒ` (dynamic). If any page is `○` (static), stop and report: it would be served without a nonce and its scripts would be blocked.

- [ ] **Step 4: Commit**

```bash
git add frontend/lib/csp.ts frontend/proxy.ts
git commit -m "Send a nonce-based CSP on every page so injected scripts don't run"
```

---

### Task 2: Documentation

**Files:**
- Modify: `README.md` (section "Deploying the pilot on a VPS", after the paragraph starting "Only Caddy is reachable from outside.")
- Modify: `docs/GATE_34_REPORT.md` (addendum list, after the "Censored values (added afterwards)" line)

- [ ] **Step 1: README**

Add after the "Only Caddy is reachable from outside." paragraph:

```markdown
Every page carries a strict Content Security Policy, set by the frontend's proxy with a fresh nonce per request: only the app's own scripts run, and pages can't send data or forms to another origin. A browser extension that injects scripts may be blocked by it; that is expected.
```

- [ ] **Step 2: Gate 34 report**

Add after the "Censored values (added afterwards)" line:

```markdown
- **Content Security Policy (added afterwards).** Every page sends a nonce-based CSP (`script-src 'self' 'nonce-…' 'strict-dynamic'`, `form-action 'self'`, `connect-src 'self'`, `frame-ancestors 'none'`). An injected inline script or event handler does not run. Checked in a browser dry run through the whole flow, from sign-in to sign-out, with no violations.
```

- [ ] **Step 3: Commit**

```bash
git add README.md docs/GATE_34_REPORT.md
git commit -m "Document the Content Security Policy"
```

---

### Task 3: Dry run from a clean clone

- [ ] **Step 1:** Clone the branch into the scratchpad, write a `.env` (`TOTP_ENCRYPTION_KEY`, `SITE_ADDRESS=localhost`, `TLS_MODE=internal`, `RESTIC_REPOSITORY=/backups/restic-local`, `RESTIC_PASSWORD`), `docker compose -p cspdry up --build -d backend frontend proxy`, create an admin with `python -m app.cli create-user`.
- [ ] **Step 2: Headers.** `curl -skI https://localhost/login` twice: both have `content-security-policy` with a `'nonce-…'`, and the two nonces differ. `curl -skI https://localhost/_next/static/...` for one asset is served (200) without being redirected.
- [ ] **Step 3: Browser flow.** In a Playwright context with `ignoreHTTPSErrors`, register `page.on('console')` and an init script that records `securitypolicyviolation` events into `window.__violations`. Sign in with the one-time password, enrol TOTP (code computed with `pyotp` in the backend container), change the password, seed the demo incident with an API token, then visit the dashboard, incident, case list, a case detail, the import page (upload `sample_data/import_examples/potassium_demo_upload.csv` with Europe/Stockholm), download the results CSV, open the audit log and sign out. Expected: every step works and `window.__violations` stays empty on every page.
- [ ] **Step 4: XSS probe.** On a signed-in page: `document.body.insertAdjacentHTML('beforeend', '<img src=x onerror="window.__xss=1">')`, wait 500 ms. Expected: `window.__xss` is undefined and a `script-src` violation was recorded. Revert-check: route the page through `context.route` with the `content-security-policy` response header removed, repeat, and confirm `window.__xss === 1`.
- [ ] **Step 5:** Tear down (`docker compose -p cspdry down -v`, remove the clone), merge `content-security-policy` into `main` locally, delete the branch.
