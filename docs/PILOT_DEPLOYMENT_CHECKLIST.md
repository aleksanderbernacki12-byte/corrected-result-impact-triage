# Pilot Deployment Checklist

From nothing to a running pilot server with backups and a tested restore. Work through it in order; each step says how to check it before moving on. The README has the reference details ([Deploying the pilot on a VPS](../README.md#deploying-the-pilot-on-a-vps), [Backups](../README.md#backups), [Users and audit](../README.md#users-and-audit)).

Plan for about half a day. Steps 1–2 involve orders and agreements that can take longer.

## 0. Before any real data

- [ ] **Agreement with the lab.** The mutual NDA template is ready. The lab also decides whether a data processing agreement (personuppgiftsbiträdesavtal) is needed, since the server would hold its results. Ask the lab's data protection officer before the first import. This checklist is not legal advice.
- [ ] **Pseudonymised data only.** Agree with the lab that `patient_ref` holds the lab's own pseudonym, never a personal identity number or name. Leave the column out and each case falls back to its `case_id`.
- [ ] **Hosting agreement.** Accept Hetzner's data processing agreement (DPA) in the Hetzner console once the account exists.

## 1. Order

- [ ] **Server:** Hetzner Cloud, location Falkenstein, Nuremberg or Helsinki (EU), a shared-vCPU type with 2 vCPU and at least 4 GB RAM (building the frontend needs the memory), image Ubuntu 24.04. Add your SSH public key when creating it, so the server never has a root password.
- [ ] **Backup storage:** Hetzner Storage Box, the smallest size is plenty, in the same account. Enable SSH access in its settings.
- [ ] **Domain:** a subdomain of a domain you control, e.g. `pilot.example.se`. Create an A record (and an AAAA record for IPv6) pointing at the server's address.

Check: `dig +short pilot.example.se` returns the server's address.

## 2. Harden the server

Sign in with `ssh root@<address>`.

- [ ] Create your own user and give it sudo and your SSH key:

      adduser pilot && usermod -aG sudo pilot
      rsync --archive --chown=pilot:pilot ~/.ssh /home/pilot

- [ ] In `/etc/ssh/sshd_config`: `PermitRootLogin no` and `PasswordAuthentication no`, then `systemctl restart ssh`. **Before closing the root session**, check in a new terminal that `ssh pilot@<address>` works.
- [ ] **Firewall:** use a Hetzner Cloud Firewall, not `ufw`, because Docker's published ports bypass `ufw`. Allow inbound TCP 22 (ideally only from your own IP), TCP 80, TCP 443 and UDP 443. Nothing else.
- [ ] **Automatic security updates:** `sudo apt install unattended-upgrades`. In `/etc/apt/apt.conf.d/50unattended-upgrades`, set `Unattended-Upgrade::Automatic-Reboot "true";` and `Unattended-Upgrade::Automatic-Reboot-Time "04:00";`. Every service restarts on its own after a reboot.
- [ ] **Clock:** `timedatectl` shows `System clock synchronized: yes`. Two-factor codes depend on it.

Check: `ssh root@<address>` is refused, and from your laptop `nc -zv <address> 8000` fails.

## 3. Docker and the code

- [ ] Install Docker Engine and the Compose plugin from Docker's own apt repository (docs.docker.com → Install Docker Engine on Ubuntu), then `sudo usermod -aG docker pilot` and sign in again.
- [ ] The repository is private: on the server, `ssh-keygen -t ed25519 -f ~/.ssh/github_deploy -N ''`, then add `~/.ssh/github_deploy.pub` as a **read-only deploy key** in the GitHub repository's settings. Clone with it:

      GIT_SSH_COMMAND='ssh -i ~/.ssh/github_deploy' git clone git@github.com:<owner>/corrected-result-impact-triage.git
      cd corrected-result-impact-triage

- [ ] Deploy a tagged version, so you always know what runs: tag it on your own machine (`git tag pilot-1 && git push origin pilot-1`), then `git checkout pilot-1` on the server.

Check: `docker compose version` prints v2.

## 4. Backups (before the first start)

Follow README → Backups → *Set up (once)* steps 1–4: SSH key in `backup/ssh/`, `known_hosts` with the Storage Box's fingerprint compared against the Hetzner console, and the `RESTIC_*` values in `.env`.

- [ ] Create a free healthchecks.io check (period 1 hour, grace 1 hour) and use its ping URL as `BACKUP_PING_URL`. It emails you when backups stop.

## 5. Configure

- [ ] Write `.env` (generate the two keys on the server; the commands are in the README):

      TOTP_ENCRYPTION_KEY=<generated>
      SITE_ADDRESS=pilot.example.se
      TLS_MODE=acme
      ACME_EMAIL=you@example.se
      RESTIC_REPOSITORY=sftp://uNNNN@uNNNN.your-storagebox.de:23/triage
      RESTIC_PASSWORD=<generated>
      BACKUP_PING_URL=https://hc-ping.com/<uuid>

- [ ] `chmod 600 .env`.
- [ ] **Store `TOTP_ENCRYPTION_KEY` and `RESTIC_PASSWORD` in your password manager now.** If the server is lost, these two values plus the repository are all you need to restore. Without them the backups can't be read and nobody can sign in with their two-factor setup.

## 6. Start

- [ ] `docker compose up -d --build`, then `docker compose logs -f proxy` until Caddy reports the certificate as obtained (usually under a minute).

Check:
- [ ] `https://pilot.example.se` shows the sign-in page with a valid certificate. `http://` redirects to `https://`.
- [ ] `curl -sI https://pilot.example.se/login` shows `strict-transport-security` and `content-security-policy`.
- [ ] Optional: ssllabs.com/ssltest gives grade A or better.
- [ ] `docker compose ps` lists four services. `backup` shows `healthy` within about 10 minutes.

## 7. First admin

- [ ] `docker compose exec backend python -m app.cli create-user --email <you> --role admin`.
- [ ] Sign in with the printed one-time password, set up two-factor authentication and choose a password.

Check: the audit log page shows your sign-in with your real IP address.

Don't seed the demo incident on the pilot server; run the demo on your own machine.

## 8. Prove the restore works (before real data)

Do this now, while the server holds nothing but your admin account. That way the test copy on your laptop holds no lab data.

- [ ] On your own machine, in a fresh clone: copy `backup/ssh/` from the server, and write a `.env` with the **same** `TOTP_ENCRYPTION_KEY`, `RESTIC_REPOSITORY` and `RESTIC_PASSWORD` (taken from the password manager, not from the server), plus `SITE_ADDRESS=localhost` and `TLS_MODE=internal`.
- [ ] `docker compose run --rm backup /backup/restore.sh latest`, then `docker compose up -d --build`.
- [ ] Sign in at https://localhost with your pilot password and your existing two-factor code.
- [ ] Remove the test copy: `docker compose down -v` and delete `backup/ssh/` and `.env` from the laptop clone.

This proves that the password manager plus the Storage Box are enough to rebuild the pilot.

## 9. Monitoring

- [ ] healthchecks.io has received its first ping (step 4).
- [ ] Add an uptime check for `https://pilot.example.se/login`, e.g. a second healthchecks.io check or UptimeRobot, so you hear about downtime before the lab does.

## 10. Users for the lab

- [ ] For each person: `docker compose exec backend python -m app.cli create-user --email <their address> --role reviewer`. Give admin only to people who need the audit log.
- [ ] Send the address of the site and the one-time password through **different channels**, e.g. the link by email and the password by phone or SMS.
- [ ] When someone leaves the pilot: `docker compose exec backend python -m app.cli disable-user --email <address>`.

## Running it

- **Update:** first check that the last backup is recent (`docker compose ps` shows `backup` healthy). Then on your machine `git tag pilot-N && git push origin pilot-N`, and on the server `git fetch --tags && git checkout pilot-N && docker compose up -d --build`. Migrations run when the backend starts.
- **Weekly:** `docker compose ps` all up, backups healthy, and a look at the audit log.
- **Disk:** logs are capped at 50 MB per service. `df -h` now and then; the database and 24 local backups are the rest.
- **End of the pilot:** export what the agreement says to hand over, then delete everything as agreed:
  - the stack with `docker compose down -v`;
  - the restic repository on the Storage Box;
  - the server itself.
