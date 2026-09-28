# Pilot Deployment Checklist

Three ways to run the app, in the order they are needed:

1. **[Demo on your own computer](#1-demo-on-your-own-computer)**: to show the tool to a lab. No server, no orders.
2. **[Pilot installed at the lab](#2-pilot-installed-at-the-lab)**: the main track. The lab runs the app on its own server, and its data never leaves the lab. This section can be handed to the lab's IT as it stands.
3. **[Optional: your own demo server](#3-optional-your-own-demo-server)**: only if you want a demo reachable online. Demo data only, never lab data.

The README has the reference details ([Docker Compose](../README.md#docker-compose), [Backups](../README.md#backups), [Users and audit](../README.md#users-and-audit)).

---

## 1. Demo on your own computer

Show the demo only after the NDA is signed; before that, talk about the problem, not the method.

- [ ] Follow README → *Running the full stack* → *Docker Compose*: write `.env` with `SITE_ADDRESS=localhost` and `TLS_MODE=internal`, run `docker compose up --build -d`, create an admin and sign in once.
- [ ] Seed the canonical demo: `python3 scripts/seed_demo_incident.py http://127.0.0.1:8000 potassium_calibration_demo`, with the token as in the README.
- [ ] Rehearse [`docs/DEMO_WALKTHROUGH.md`](./DEMO_WALKTHROUGH.md) once, start to finish.
- [ ] For the meeting: share only the browser window (Teams, Zoom or similar), not the whole screen, and close unrelated tabs.
- [ ] Afterwards, to start fresh: `docker compose down -v`.

---

## 2. Pilot installed at the lab

*For the lab's IT and the pilot lead.* The app runs on a server inside the lab's network. The developer does not need access to the server or the data. If the lab wants help, a screen-sharing session is enough.

### 2.0 Before installing

- [ ] **The NDA is signed** by both parties.
- [ ] **The lab has approved the installation internally**, typically IT security and, where relevant, the data protection officer. The lab owns the data and the server; nothing is sent to the developer.
- [ ] **Pseudonymised data only:** `patient_ref` holds the lab's own pseudonym, never a personal identity number or name. Leave the column out and each case falls back to its `case_id`.

### 2.1 What the server needs

- [ ] A Linux server or VM (x86-64) with **Docker Engine and the Compose plugin v2**. Size: 2 vCPU, 4 GB RAM (building the frontend needs the memory) and 20 GB disk.
- [ ] A **host name** in the lab's DNS, e.g. `triage.lab.example`, and a **certificate** for it from the lab's own CA: the chain as `cert.pem` and the key as `key.pem`.
- [ ] **Network:** inbound TCP 443 (and 80, which only redirects to HTTPS) from the users' workstations. No inbound access from the internet is needed.
- [ ] **Internet access** is needed only while building the images (base images, Python and npm packages, fonts). If the server has none, build on a machine that does and move the images over. Build in the same unpacked `triage/` directory as on the server (2.2), because Docker names the images after the directory. The build machine needs a `.env` too, but any values will do: nothing from it is built into the images.

      docker compose build && docker pull caddy:2
      docker save -o triage-images.tar $(docker compose config --images)
      # on the server:
      docker load -i triage-images.tar && docker compose up -d --no-build

  At runtime the app makes no outbound connections, except to backup storage if you choose an off-server repository (2.3).
- [ ] **Clock synchronised** (NTP). Two-factor codes depend on it.

### 2.2 The code

- [ ] The developer delivers a tagged version as an archive, e.g. `triage-pilot-1.tar.gz`, made with `git archive --format=tar.gz --prefix=triage/ pilot-1`. Unpack it on the server; every command below runs in that directory.
- [ ] Put the certificate in `proxy/certs/cert.pem` and `proxy/certs/key.pem`.

### 2.3 Backups

The `backup` service makes a consistent copy of the database every hour, checks its audit chain, and stores it with restic, encrypted. Choose where the repository lives:

- **Option A: the lab's own SFTP storage.** `RESTIC_REPOSITORY=sftp://user@host:port/triage`, plus an SSH key and `known_hosts` in `backup/ssh/` (README → Backups, steps 2–3).
- **Option B: on the server, covered by the lab's normal server backup.** `RESTIC_REPOSITORY=/backups/restic-local`. The lab's backup must then include the Docker volume `local_backups`. Back up that volume, not the live database file: a copy of the live SQLite file taken mid-write may be unusable, while the files in `local_backups` are always consistent.

Either way, `docker compose ps` shows `backup` as `healthy` when the last successful copy is under two hours old.

### 2.4 Configure

- [ ] Write `.env` next to `docker-compose.yml` (the commands that generate the keys are in the README):

      TOTP_ENCRYPTION_KEY=<generated>
      SITE_ADDRESS=triage.lab.example
      TLS_MODE=files
      RESTIC_REPOSITORY=<per 2.3>
      RESTIC_PASSWORD=<generated>

- [ ] `chmod 600 .env`.
- [ ] **Store `TOTP_ENCRYPTION_KEY` and `RESTIC_PASSWORD` in the lab's password vault.** Without the first, nobody can sign in with their existing two-factor setup after a restore. Without the second, the backups can't be read.

### 2.5 Start and check

- [ ] `docker compose up -d --build`.
- [ ] `https://triage.lab.example` shows the sign-in page, and the browser trusts the certificate. `http://` redirects to `https://`.
- [ ] `curl -sI https://triage.lab.example/login` shows `strict-transport-security` and `content-security-policy`.
- [ ] `docker compose ps` lists four services. `backup` becomes `healthy` within about 10 minutes.
- [ ] Every service restarts on its own after a reboot. If a maintenance window allows it, reboot once and check again.

### 2.6 First admin

- [ ] `docker compose exec backend python -m app.cli create-user --email <pilot lead> --role admin`.
- [ ] The pilot lead signs in with the printed one-time password, sets up two-factor authentication and chooses a password.
- [ ] The audit log page shows that sign-in.

### 2.7 Prove the restore works (before real data)

Do this while the database holds nothing but the admin account.

- [ ] Wait until `backup` is `healthy`, so at least one copy exists.
- [ ] `docker compose stop backend backup`
- [ ] `docker compose run --rm backup /backup/restore.sh latest`
- [ ] `docker compose up -d`, then sign in with the existing password and two-factor code.

The restore checks the copy's audit chain before changing anything, and keeps the replaced database as `….before-restore-<time>`.

### 2.8 Users

- [ ] For each reviewer: `docker compose exec backend python -m app.cli create-user --email <address> --role reviewer`. Give admin only to people who need the audit log.
- [ ] Hand over the one-time password through a different channel from the link, e.g. in person or by phone.
- [ ] When someone leaves the pilot: `docker compose exec backend python -m app.cli disable-user --email <address>`.

### 2.9 The first incident

- [ ] Create the incident and its historical rules as agreed in the pilot plan.
- [ ] Import the cases on the incident's *Import cases* page. The column format is described on that page. If any row has a problem, nothing is imported and every problem is listed, so the file can be fixed in one pass.

### 2.10 Running it

- **Update:** the developer delivers a new archive (`pilot-N`). Check that `backup` is `healthy`, unpack the archive over the existing directory (keep `.env`, `proxy/certs/` and `backup/ssh/`), then run `docker compose up -d --build`. Database migrations run when the backend starts.
- **Weekly:** `docker compose ps` shows everything up and `backup` healthy; take a look at the audit log.
- **Disk:** logs are capped at 50 MB per service. The rest is the database and the 24 newest local copies.
- **End of the pilot:** export what the pilot plan says to keep (results CSV, audit log CSV), then remove everything:
  - the stack with `docker compose down -v`;
  - the restic repository;
  - the directory.

---

## 3. Optional: your own demo server

Only if a demo must be reachable online, for example for a lab to try on its own after the NDA. **Demo data only; no lab data on this server.** It costs a few euros a month.

1. **Order** (Hetzner):
   - a Cloud server in the EU (Falkenstein, Nuremberg or Helsinki), Ubuntu 24.04, 2 vCPU and at least 4 GB RAM, with your SSH public key added when creating it;
   - a Storage Box, the smallest size, with SSH access enabled;
   - a subdomain with an A record pointing at the server.

   Accept Hetzner's data processing agreement in the console.
2. **Harden the server:**
   - Create a sudo user with your key: `adduser pilot && usermod -aG sudo pilot`, then `rsync --archive --chown=pilot:pilot ~/.ssh /home/pilot`.
   - Set `PermitRootLogin no` and `PasswordAuthentication no`. Check that the new user can sign in before closing the root session.
   - Use a Hetzner Cloud Firewall allowing TCP 22 (ideally only from your IP), TCP 80, TCP 443 and UDP 443. Don't use `ufw`: Docker's published ports bypass it.
   - Install `unattended-upgrades` with automatic reboot at 04:00. The services restart on their own after the reboot.
3. **Docker and code:**
   - Install Docker Engine from Docker's apt repository.
   - Add a read-only GitHub deploy key and clone with it.
   - `git checkout` a tag.
4. **Backups:** follow README → Backups, steps 1–4, against the Storage Box. Use a healthchecks.io ping URL as `BACKUP_PING_URL`.
5. **`.env`:**
   - `SITE_ADDRESS=<subdomain>`, `TLS_MODE=acme` and `ACME_EMAIL=<you>`;
   - `TOTP_ENCRYPTION_KEY`, `RESTIC_REPOSITORY`, `RESTIC_PASSWORD` and `BACKUP_PING_URL`;
   - then `chmod 600 .env`.

   Keep the two secrets in your password manager.
6. **Start:** `docker compose up -d --build`. Caddy obtains the certificate on the first request. Check HTTPS, the headers, and `docker compose ps`.
7. **Admin and demo data:** create an admin and seed `potassium_calibration_demo`, as on your own computer.
8. **Uptime check:** add one for `/login`, so you notice if the demo is down.
