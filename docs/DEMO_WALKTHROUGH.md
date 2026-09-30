# Demo Walkthrough

Target time: 7-9 minutes. No developer assistance or source code required.

Everything in this incident is **synthetic demonstration data** — generated, not
observed. The numbers below (case counts, percentages, example case IDs) come
from one deterministic seeded run of the generator and will be exactly
reproducible if you follow the setup steps, but they do not represent a real
laboratory incident or real patients.

## Setup (one time)

```bash
cat > .env <<EOF
TOTP_ENCRYPTION_KEY=$(python3 -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())')
SITE_ADDRESS=localhost
TLS_MODE=internal
RESTIC_REPOSITORY=/backups/restic-local
RESTIC_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')
EOF
docker compose up --build -d
docker compose exec backend python -m app.cli create-user --email you@lab.example --role admin
```

If you'll show the demo over a screen share, trust Caddy's local certificate
first so the browser doesn't open on a certificate warning (macOS):

```bash
docker compose cp proxy:/data/caddy/pki/authorities/local/root.crt caddy-local-root.crt
sudo security add-trusted-cert -d -r trustRoot -k /Library/Keychains/System.keychain caddy-local-root.crt
```

Open **https://localhost** and sign in with the printed one-time
password. You scan a QR code with an authenticator app, enter its code, and
choose your own password. Then seed the demo incident:

```bash
export TRIAGE_API_TOKEN=$(docker compose exec -T backend python -m app.cli issue-token --email you@lab.example)
python3 scripts/seed_demo_incident.py http://127.0.0.1:8000 potassium_calibration_demo
```

Then reload **https://localhost**. Step 12 (import) is only shown to
admins; a reviewer can do every other step. (If you're running the app without
Docker, see the main [README](../README.md) for the local dev-server
instructions — the seed command is the same either way.)

Every page in this app carries a small banner: **"Retrospective analysis
only. No clinical recommendation."** Keep that framing in mind throughout —
this tool answers one narrow question (would a documented correction have
changed a historical decision?), not a clinical one.

---

## 1. Open the incident

Go to **https://localhost** and click into **"Potassium Calibration Demo
(Synthetic)"**, or navigate directly to
`/incidents/POTASSIUM-CALIBRATION-DEMO`.

You'll land on the incident overview. Read the **Description** field first —
it opens with `SYNTHETIC DEMONSTRATION DATA` in capitals, on purpose. This is
the pattern the whole app follows: synthetic data is labeled in the data
itself, not only in documentation you might not have open.

## 2. Understand the correction

Still on the incident page, look at **Correction domain**:

> Relative interval: corrected value = original − [0.2, 0.5]

This is the incident's premise: analyzer `ANALYZER-DEMO-7` had a documented
positive calibration bias — every potassium result it reported during the
affected window was somewhere between 0.2 and 0.5 mmol/L too high. The true
value could be anywhere in that corrected range; the app never assumes a
single point estimate.

**Case count: 1,000.**

## 3. Run / view the analysis

The incident has already been analyzed (see **Analysis status**: "Analyzed
(1000 results, last run ...)"). You can re-run it yourself with the **Run
analysis** button in the top right — this is safe to click as many times as
you like: each run appends a new, timestamped result per case rather than
overwriting the previous one (full audit history, never silently lost).

## 4. Inspect dashboard totals

Click **Dashboard** in the top nav (or go to
`/dashboard?incident=POTASSIUM-CALIBRATION-DEMO`).

You should see:

| Metric | Value |
|---|---|
| Total affected | 1000 |
| Material | 262 |
| Immaterial | 638 |
| Indeterminate | 50 |
| Non-replayable | 50 |
| Review queue | 362 |
| Review Compression Ratio | 63.8% |

Review queue = Material + Indeterminate + Non-replayable (362), i.e. the
cases that still need a human to look at them. Review Compression Ratio is
the fraction of the incident that did **not** need review (1 − 362/1000).
These totals reflect the *latest* result per case — re-running analysis
(step 3) will never change these numbers unless you also change the data,
even though every run's history is kept.

## 5. Filter MATERIAL cases

From the incident page click **"View case list"**, or go to
`/incidents/POTASSIUM-CALIBRATION-DEMO/cases`. Click the **Material** filter
tab.

The header changes to "Page 1 of 6 · 262 cases matching this filter" — 262,
exactly matching the Dashboard's Material count from step 4. Filtering never
changes the underlying totals, only which rows are shown.

## 6. Open a MATERIAL case

Click case **P0017** (or any row on the Material-filtered list). You'll see,
without needing to read any source code:

- **Original value / unit**: 6.27 mmol/L
- **Correction domain**: [5.77, 6.07] mmol/L
- **Historical rule**: RULE-K-DEMO-V3 (v3) — the rule's *version* is shown,
  not just its name
- **Historical output**: CRITICAL
- **Reason**: "Corrected value 5.77 changes classification from 'CRITICAL'
  to 'HIGH'"
- **Witness**: `{"potassium": 5.77}` — the specific corrected value that
  flips the classification
- **Evaluator**: interval_v1 v1.0.0, and an **Analysis timestamp**

The safety notice directly under the case header spells out what MATERIAL
does and doesn't mean.

## 7. Inspect its witness

That's the **Witness** field from step 6: it's explicitly labeled *"the
corrected value that changes the classification"*. This is the
counterexample that proves materiality — the engine isn't guessing, it's
reporting the exact point in the corrected domain where the historical
decision would have flipped.

## 8. Open an IMMATERIAL case

Click **← Back to case list**, switch the filter to **Immaterial**, and open
case **P0001**. Same layout, different verdict:

- **Original value**: 3.27 mmol/L, **Correction domain**: [2.77, 3.07] mmol/L
- **Reason**: "All admissible corrected values in [2.77, 3.07] remain
  classified as 'LOW'"
- **Immateriality certificate**: `{"domain": [2.77, 3.07], "label": "LOW"}`

## 9. Inspect its certificate

That's the certificate from step 8 — labeled *"proof the classification is
invariant"*. It's the flip side of a witness: instead of one point that
changes the answer, it's the whole domain the correction could have landed
in, together with the single label that every point in it maps to. Re-read
the safety notice on this page: *"IMMATERIAL means the classification is
invariant under the modeled correction and the historical decision rule
that applied at the time. It does not mean the result was clinically
safe."*

## 10. Inspect a NON_REPLAYABLE case

Filter the case list to **Non-replayable** and open case **P0901**.

- **Historical rule**: `missing`
- **Reason**: "Historical decision rule is unavailable for this case"

No witness, no certificate, no materiality verdict either way — this case's
historical decision can't be faithfully reconstructed (in this demo, its
`historical_rule_id` was never recorded), so the app refuses to guess.

## 11. Export results

Back on the case list (any filter), click **Export CSV** in the top right.
The download reflects whatever status filter is currently active — with no
filter, it downloads all 1,000 rows; with `Material` selected, it downloads
exactly those 262. It holds one row per case (its latest result), ordered by
case id, so the counts match the Dashboard even after you re-run analysis in
step 3; the full per-run history stays on each case's Audit history.

Each row carries the case's inputs as well as the verdict: original value
(always a number; a censored value's `<` or `>` sits in the `censoring`
column), unit, case timestamp, correction domain, historical rule id and version,
historical output, then status, reason, witness/certificate (as JSON),
evaluator and correction hash. All timestamps are UTC with an explicit
offset. Someone reviewing the file later doesn't need the running app to
understand any row.

## 12. Import your own cases

This is the step a partner cares about most: getting *their* data in. The
two files in `sample_data/import_examples/` are shaped like a Swedish
laboratory system's Excel export: semicolon-separated, decimal commas
(`6,27`), and local wall-clock times with no UTC offset.

Go back to the incident page and click **Import cases**.

**First, the file with errors.** Choose
`potassium_demo_upload_with_errors.csv`, set *Timestamps without a UTC
offset are in* to **Europe/Stockholm**, and click **Import cases**. The
result is "Nothing was imported — 3 problems":

| Line | Problem |
|---|---|
| 7 | original_value '3,0 H' is not a plain decimal number — the analyzer's flag was exported into the value cell |
| 8 | analyte 'Na' does not match the incident's analyte 'K' |
| 10 | timestamp '2026-02-05 09:25' (08:25 UTC) is outside the incident's affected period |

Nothing is stored, not even the seven valid rows. A file that needs fixing
is never half-imported. The file and the timezone stay selected, so you can
correct the file and upload it again right away.

**Then, the corrected file.** Choose `potassium_demo_upload.csv` (same ten
cases, three problems fixed), keep **Europe/Stockholm**, and click **Import
cases**. You'll see "Imported 10 cases." The local time `2026-02-02 08:15`
is stored as `07:15 UTC`, and `6,27` is stored as 6.27.

Click **Run analysis**. You land on the Dashboard with the ten new cases
included:

| Metric | Value |
|---|---|
| Total affected | 1010 |
| Material | 266 (+4: U001, U003, U005, U008) |
| Immaterial | 643 (+5) |
| Indeterminate | 50 |
| Non-replayable | 51 (+1: U010 has no historical rule id) |
| Review queue | 367 |
| Review Compression Ratio | 63.7% |

Case ids are unique within an incident, so uploading the same file twice
to this incident is refused with a clear conflict message. To run this step again, reset the
demo (`docker compose down -v`, then the setup commands).

---

## What this demo does not do

- It does not make or imply a clinical recommendation about any patient.
- It does not claim any of these 1,000 cases, or the ten example upload
  cases in step 12, are real.
- It does not extrapolate beyond the modeled correction — MATERIAL/IMMATERIAL
  are statements about the *documented* correction range only.

If you came here from `docs/GATE_31_REPORT.md`, this walkthrough is the
demo it describes.
