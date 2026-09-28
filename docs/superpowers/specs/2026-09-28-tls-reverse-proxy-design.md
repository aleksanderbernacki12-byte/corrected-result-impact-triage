# TLS Reverse Proxy for the Pilot — Design

Date: 2026-09-28
Status: approved
Builds on: Gate 34 (`gate-34-auth-and-audit`). Its report requires a reverse proxy with TLS before real partner data goes in: the session cookie is `Secure`, and the audit IP is only trustworthy when a proxy sets `X-Forwarded-For`.

## Goal

The Compose stack serves the app over HTTPS only, from a certificate that is either obtained automatically or supplied by the lab, and every audit entry records the client's real IP address.

## Scope

In scope: a Caddy container in front of the frontend, three TLS modes chosen in `.env`, security headers, deployment documentation, and a dry run that proves the IP can no longer be spoofed.

Out of scope:
- a host firewall;
- a Content-Security-Policy, which needs Next.js's inline scripts mapped first;
- HSTS preload;
- backups of the SQLite volume (needed before the pilot, but a separate task);
- local development without Docker, which stays on `next dev` over plain HTTP.

## Where the pilot runs

This is not decided. The default is the operator's own VPS with a domain and Let's Encrypt. A lab that wants the app inside its own network supplies a certificate instead. One setting in `.env` switches between them.

## Approach

**Caddy as one more Compose service.** It obtains and renews Let's Encrypt certificates on its own, redirects HTTP to HTTPS, and needs about ten lines of configuration.

Rejected alternatives:
- **nginx + certbot:** two containers and a renewal schedule to run and reload. More moving parts, and no gain for a pilot with a handful of users.
- **Traefik:** configured through Docker labels and built for dynamic routing across many services. Too much for one frontend.

Caddy's `reverse_proxy` ignores incoming `X-Forwarded-*` headers from clients that are not trusted proxies, and sets `X-Forwarded-For` to the address of the connection. No proxies are trusted by default. Next.js keeps that value, because it only fills the header in when it is missing, and forwards it to the backend, which records its last entry. So the audit IP becomes the real client address without any code change.

## Components

### `docker-compose.yml`

- New service `proxy`, image `caddy:2`:
  - publishes `80:80`, `443:443` and `443:443/udp` (HTTP/3);
  - mounts `./proxy/Caddyfile`, `./proxy/tls/` and `./proxy/certs/` read-only;
  - keeps `/data` and `/config` in named volumes `caddy_data` and `caddy_config`, so a restart does not request new certificates and run into Let's Encrypt's rate limits;
  - reads `SITE_ADDRESS`, `TLS_MODE` and `ACME_EMAIL` from `.env`;
  - depends on `frontend`.
- `frontend` loses its `ports:`; it is reachable only on the Compose network. `SESSION_COOKIE_SECURE` is removed, so the cookie is always `Secure`.
- `backend` stays on `127.0.0.1:8000`, which the seed script needs.

### `proxy/Caddyfile`

```caddy
{$SITE_ADDRESS} {
	import tls/{$TLS_MODE:acme}.caddy
	encode zstd gzip
	header {
		Strict-Transport-Security "max-age=31536000"
		X-Content-Type-Options nosniff
		X-Frame-Options DENY
		Referrer-Policy strict-origin-when-cross-origin
		-Server
	}
	reverse_proxy frontend:3000
}
```

### TLS modes (`proxy/tls/*.caddy`)

| `TLS_MODE` | For | File content |
|---|---|---|
| `acme` (default) | Own VPS with a public domain | `tls {$ACME_EMAIL}`: Let's Encrypt, with the email for expiry warnings |
| `files` | The lab's internal network | `tls /certs/cert.pem /certs/key.pem`: the lab's certificate and key, placed in `./proxy/certs/` (git-ignored) |
| `internal` | Local testing and dry runs | `tls internal`: Caddy's own local CA, with `SITE_ADDRESS=localhost` |

`.env` gains `SITE_ADDRESS` (always required), `TLS_MODE` (default `acme`) and `ACME_EMAIL` (required in `acme` mode, where an empty value would leave a bare `tls` directive; `caddy validate` in step 1 covers this). `.gitignore` gains `proxy/certs/`.

## Verification

The repo has no CI, so verification is manual and recorded in `docs/GATE_34_REPORT.md` as an addendum:

1. `caddy validate` in the `caddy:2` image passes for all three modes. `acme` can only be validated locally, not issued, because Let's Encrypt needs a public domain.
2. Dry run from a clean clone with `TLS_MODE=internal` and `SITE_ADDRESS=localhost`:
   - `http://localhost` redirects to `https://localhost`;
   - responses carry HSTS, `X-Content-Type-Options`, `X-Frame-Options` and `Referrer-Policy`, and no `Server` header;
   - port 3000 is closed on the host;
   - the session cookie carries `Secure`;
   - the full sign-in flow works over HTTPS;
   - **a sign-in sent with `X-Forwarded-For: 6.6.6.6` is recorded in the audit log with the real client address, not `6.6.6.6`.**
3. `TLS_MODE=files` serves a self-signed certificate created with `openssl`.

## Documentation

- README: a "Deploying the pilot on a VPS" section:
  1. point a DNS A record at the server;
  2. open ports 80 and 443;
  3. fill in `.env` with `SITE_ADDRESS`, `ACME_EMAIL` and `TOTP_ENCRYPTION_KEY`;
  4. run `docker compose up -d`.

  It also explains how to switch to the lab's certificate. The local Docker instructions move to `https://localhost` with `TLS_MODE=internal`, with how to trust Caddy's local root certificate or accept the browser warning.
- `docs/DEMO_WALKTHROUGH.md`: URLs move to `https://localhost`.
- `docs/GATE_34_REPORT.md`: the IP limitation is marked resolved behind Caddy, and still present for local development without Docker.
