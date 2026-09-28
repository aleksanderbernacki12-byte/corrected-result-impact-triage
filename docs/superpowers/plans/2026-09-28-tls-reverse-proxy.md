# TLS Reverse Proxy Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Compose stack serves the app over HTTPS only, through Caddy, and the audit log records the client's real IP.

**Architecture:** A `caddy:2` container is the only public entry (80/443) and proxies to the frontend on the Compose network. `TLS_MODE` in `.env` imports one of three small TLS snippets: Let's Encrypt, the lab's own certificate files, or Caddy's local CA. Caddy ignores client-sent `X-Forwarded-For` and sets it to the connecting address, which Next.js and the backend already pass through and record.

**Tech Stack:** Caddy 2 (Caddyfile), Docker Compose, openssl (test certificate only).

**Spec:** [docs/superpowers/specs/2026-09-28-tls-reverse-proxy-design.md](../specs/2026-09-28-tls-reverse-proxy-design.md)

---

## Conventions

- Start with `git status` and `git log --oneline -5` in the repo root; stop and ask on anything unrecognised. Work on a branch `tls-proxy`.
- Commit messages in English, saying why, ending with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Stage files by name.
- There are no automated tests for Caddy configuration. `caddy validate` is the check for each config change, and Task 3 is the end-to-end check. The backend suite (329 tests) must stay green: `cd backend && .venv/bin/python -m pytest -q`.

## File structure

- Create `proxy/Caddyfile`: the site block (TLS import, compression, security headers, proxy to `frontend:3000`).
- Create `proxy/tls/acme.caddy`, `proxy/tls/files.caddy`, `proxy/tls/internal.caddy`: one `tls` line each.
- Create `proxy/certs/.gitkeep`: the mount point for a lab's certificate. Its contents are git-ignored.
- Modify `docker-compose.yml`, `.gitignore`, `README.md`, `docs/DEMO_WALKTHROUGH.md`, `docs/GATE_34_REPORT.md`.

---

### Task 1: Caddy configuration

**Files:**
- Create: `proxy/Caddyfile`, `proxy/tls/acme.caddy`, `proxy/tls/files.caddy`, `proxy/tls/internal.caddy`, `proxy/certs/.gitkeep`
- Modify: `.gitignore`

- [ ] **Step 1: Write the site config**

`proxy/Caddyfile`:

```caddy
# The only public entry point. TLS_MODE picks a snippet from tls/:
# acme (Let's Encrypt, default), files (the lab's certificate) or internal
# (Caddy's local CA, for localhost). reverse_proxy ignores X-Forwarded-For
# sent by clients and sets it to the connecting address, which is what the
# audit log records.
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

`proxy/tls/acme.caddy`:

```caddy
tls {$ACME_EMAIL}
```

`proxy/tls/files.caddy`:

```caddy
tls /certs/cert.pem /certs/key.pem
```

`proxy/tls/internal.caddy`:

```caddy
tls internal
```

Create an empty `proxy/certs/.gitkeep`, and append to `.gitignore`:

```text
proxy/certs/*
!proxy/certs/.gitkeep
```

- [ ] **Step 2: Validate all three modes**

The mount paths match the Compose service in Task 2.

```bash
validate() {
  docker run --rm -v "$PWD/proxy/Caddyfile:/etc/caddy/Caddyfile:ro" -v "$PWD/proxy/tls:/etc/caddy/tls:ro" \
    -v "$PWD/$3:/certs:ro" -e SITE_ADDRESS="$1" -e TLS_MODE="$2" -e ACME_EMAIL=ops@example.com \
    caddy:2 caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
}
mkdir -p "$TMPDIR/tls-test-certs"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj "/CN=localhost" \
  -keyout "$TMPDIR/tls-test-certs/key.pem" -out "$TMPDIR/tls-test-certs/cert.pem"
validate pilot.example.com acme proxy/certs
validate localhost internal proxy/certs
docker run --rm -v "$PWD/proxy/Caddyfile:/etc/caddy/Caddyfile:ro" -v "$PWD/proxy/tls:/etc/caddy/tls:ro" \
  -v "$TMPDIR/tls-test-certs:/certs:ro" -e SITE_ADDRESS=localhost -e TLS_MODE=files \
  caddy:2 caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
```

Expected: `Valid configuration` three times.

Then check that an empty `ACME_EMAIL` is caught: run the `acme` command with `-e ACME_EMAIL=` instead. Expected: an error, not `Valid configuration`. If Caddy accepts a bare `tls`, record that in Task 4's README text ("`ACME_EMAIL` is required") and move on. The spec only requires that the empty case is known.

- [ ] **Step 3: Commit**

```bash
git add proxy .gitignore
git commit -m "Add a Caddy config that serves the app over HTTPS in three certificate modes"
```

---

### Task 2: Compose

**Files:**
- Modify: `docker-compose.yml`

- [ ] **Step 1: Put Caddy in front and close the frontend port**

Replace the whole of `docker-compose.yml` with:

```yaml
services:
  backend:
    build: ./backend
    # Loopback only: the frontend reaches the backend over the Compose
    # network, and the host can still run the seed script.
    ports:
      - "127.0.0.1:8000:8000"
    environment:
      - DATABASE_URL=sqlite:////app/data/corrected_result_impact_triage.db
      - TOTP_ENCRYPTION_KEY=${TOTP_ENCRYPTION_KEY:?Set TOTP_ENCRYPTION_KEY in .env (see README)}
    volumes:
      - backend_data:/app/data

  frontend:
    build: ./frontend
    # No published port: only the proxy reaches it.
    environment:
      - API_BASE_URL=http://backend:8000
    depends_on:
      - backend

  proxy:
    image: caddy:2
    ports:
      - "80:80"
      - "443:443"
      - "443:443/udp"
    environment:
      - SITE_ADDRESS=${SITE_ADDRESS:?Set SITE_ADDRESS in .env (see README)}
      - TLS_MODE=${TLS_MODE:-acme}
      - ACME_EMAIL=${ACME_EMAIL:-}
    volumes:
      - ./proxy/Caddyfile:/etc/caddy/Caddyfile:ro
      - ./proxy/tls:/etc/caddy/tls:ro
      - ./proxy/certs:/certs:ro
      # Certificates and ACME account survive restarts, so they are not
      # requested again (Let's Encrypt rate-limits repeat requests).
      - caddy_data:/data
      - caddy_config:/config
    depends_on:
      - frontend

volumes:
  backend_data:
  caddy_data:
  caddy_config:
```

- [ ] **Step 2: Check the file parses**

Run: `SITE_ADDRESS=localhost TOTP_ENCRYPTION_KEY=x docker compose config --quiet && echo ok`
Expected: `ok`.

- [ ] **Step 3: Commit**

```bash
git add docker-compose.yml
git commit -m "Route all traffic through the proxy and stop publishing the frontend port"
```

---

### Task 3: Dry run from a clean clone

No files change unless something fails. A fix goes in its own commit in the real repo, and the dry run is then repeated.

- [ ] **Step 1: Start the stack in internal mode**

Check first that ports 80, 443, 3000 and 8000 are free: `lsof -nP -iTCP:80 -iTCP:443 -iTCP:3000 -iTCP:8000 -sTCP:LISTEN`.

```bash
D="$TMPDIR/tls-dry-run"; rm -rf "$D" && git clone -q --branch tls-proxy ~/corrected-result-impact-triage "$D" && cd "$D"
cat > .env <<EOF
TOTP_ENCRYPTION_KEY=$(python3 -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())')
SITE_ADDRESS=localhost
TLS_MODE=internal
EOF
docker compose up --build -d
docker compose exec backend python -m app.cli create-user --email admin@lab.example --role admin
```

- [ ] **Step 2: Transport checks**

```bash
curl -sI http://localhost | head -3                       # expect 308 and Location: https://localhost/
curl -skI https://localhost/login                         # expect 200 with the four headers below
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3000 || true   # expect 000: connection refused
```

The `https` response must contain `strict-transport-security: max-age=31536000`, `x-content-type-options: nosniff`, `x-frame-options: DENY` and `referrer-policy: strict-origin-when-cross-origin`, and no `server:` header.

- [ ] **Step 3: Sign-in over HTTPS (Playwright)**

Sign in at `https://localhost` with the one-time password, go through enrollment (compute the code with `backend/.venv/bin/python -c "import pyotp; print(pyotp.TOTP('<key>').now())"`), then change the password. If the browser refuses Caddy's local certificate, trust it for the run as described in Task 4's README text, or use a Playwright context that ignores HTTPS errors. Check in the browser's cookies that `triage_session` has `Secure` and `HttpOnly`.

- [ ] **Step 4: The audit IP can no longer be spoofed**

Seed with a token, then send a signed-in page request with a forged header, once through Caddy and once straight to the frontend inside the network as a control:

```bash
TOKEN=$(docker compose exec -T backend python -m app.cli issue-token --email admin@lab.example)
curl -sk -o /dev/null -H 'X-Forwarded-For: 6.6.6.6' --cookie "triage_session=$TOKEN" https://localhost/
docker compose exec -T proxy wget -qO /dev/null --header 'X-Forwarded-For: 7.7.7.7' --header "Cookie: triage_session=$TOKEN" http://frontend:3000/
docker compose exec -T backend python -c "
import sqlite3
c = sqlite3.connect('/app/data/corrected_result_impact_triage.db')
for row in c.execute(\"SELECT seq, action, ip FROM audit_log WHERE action = 'incident.list' ORDER BY seq DESC LIMIT 2\"):
    print(row)
"
```

Expected:
- The older of the two `incident.list` rows (through Caddy) has the Docker gateway address, not `6.6.6.6`.
- The newer row (the control) has `7.7.7.7`, which shows the test would catch spoofing.

- [ ] **Step 5: Files mode**

The test certificate is the one from Task 1 Step 2; if `$TMPDIR/tls-test-certs` is gone, run that `openssl req` command again.

```bash
docker compose down
cp "$TMPDIR/tls-test-certs/cert.pem" "$TMPDIR/tls-test-certs/key.pem" proxy/certs/
sed -i '' 's/^TLS_MODE=internal$/TLS_MODE=files/' .env
docker compose up -d
echo | openssl s_client -connect localhost:443 -servername localhost 2>/dev/null | openssl x509 -noout -subject -enddate
```

Expected: `subject=CN=localhost` with an end date about one day ahead, which is the self-signed test certificate, not Caddy's local CA.

- [ ] **Step 6: Tear down**

```bash
docker compose down -v && cd .. && rm -rf "$D" "$TMPDIR/tls-test-certs"
```

---

### Task 4: Documentation

**Files:**
- Modify: `README.md`, `docs/DEMO_WALKTHROUGH.md`, `docs/GATE_34_REPORT.md`

- [ ] **Step 1: README, local Docker section**

Change the `.env` step in `### Docker Compose` so it also writes `SITE_ADDRESS=localhost` and `TLS_MODE=internal`:

```bash
cat > .env <<EOF
TOTP_ENCRYPTION_KEY=$(python3 -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())')
SITE_ADDRESS=localhost
TLS_MODE=internal
EOF
```

Change the `up` comment to `# https://localhost (the only public port); the backend listens on 127.0.0.1:8000 only`. Change "Open http://127.0.0.1:3000" to "Open https://localhost". Replace the `SESSION_COOKIE_SECURE` paragraph with:

```markdown
`TLS_MODE=internal` uses a certificate from Caddy's own local authority, so the browser warns once. To trust it on macOS instead:

    docker compose cp proxy:/data/caddy/pki/authorities/local/root.crt caddy-local-root.crt
    sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain caddy-local-root.crt
```

- [ ] **Step 2: README, deployment section**

Add after the Docker sections:

```markdown
## Deploying the pilot on a VPS

1. Point a DNS A (and AAAA) record for your domain, e.g. `pilot.example.se`, at the server.
2. Open ports 80 and 443 (443 over UDP too, for HTTP/3). Port 80 must stay open: Let's Encrypt checks it, and Caddy uses it to redirect to HTTPS.
3. Write `.env`:

       TOTP_ENCRYPTION_KEY=<generate as above; keep a copy off the server>
       SITE_ADDRESS=pilot.example.se
       ACME_EMAIL=you@example.se

4. `docker compose up -d --build`. Caddy obtains the certificate on the first request and renews it on its own. Then create the first admin as above.

`ACME_EMAIL` is required in this mode: Let's Encrypt writes to it before a certificate would expire.

**Inside a lab's network** (not reachable from the internet), use the lab's certificate instead: put the certificate chain in `proxy/certs/cert.pem` and its key in `proxy/certs/key.pem`, and set `TLS_MODE=files` and `SITE_ADDRESS` to the host name the certificate is issued for.

Only Caddy is reachable from outside. It ignores `X-Forwarded-For` sent by clients and sets it to the connecting address, so the IP in the audit log is the client's real one. That holds as long as nothing else sits in front of Caddy. A CDN or load balancer in front would need `trusted_proxies` configured.
```

- [ ] **Step 3: Walkthrough**

In `docs/DEMO_WALKTHROUGH.md`, use the same `.env` block as Step 1 in the setup, and replace every `http://127.0.0.1:3000` with `https://localhost`. Leave `http://127.0.0.1:8000` in the seed command unchanged.

- [ ] **Step 4: Gate report addendum**

In `docs/GATE_34_REPORT.md` §6, replace the first bullet (the IP limitation) with:

```markdown
- ~~**The recorded IP is only trustworthy behind a reverse proxy.**~~ Resolved afterwards for the Compose stack: Caddy is now the only public entry and overwrites `X-Forwarded-For`. In the dry run, a request with `X-Forwarded-For: 6.6.6.6` through Caddy was recorded with the real address, while the same request sent straight to the frontend inside the network was recorded as spoofed. Local development without Docker (`next dev`) still takes the header on trust.
```

and change the final verdict paragraph's last sentence to: "The Compose stack now includes a Caddy proxy with TLS (see the README's deployment section); deploy it with a real domain or the lab's certificate before real partner data goes in."

- [ ] **Step 5: Commit**

```bash
git add README.md docs/DEMO_WALKTHROUGH.md docs/GATE_34_REPORT.md
git commit -m "Document HTTPS deployment and record that the audit IP is now trustworthy"
```

Then run the backend suite once more, and follow superpowers:finishing-a-development-branch.
