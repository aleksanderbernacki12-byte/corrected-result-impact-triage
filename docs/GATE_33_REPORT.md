# Gate 33: Import Hardening Against Real LIS Exports

Date: 2026-09-26
Scope: `corrected-result-impact-triage/` starting from tag `gate-32-timezone-and-export-hardening` (commit `9eb9006`)
Objective: a design partner will upload their own laboratory-system export, not our clean UTC demo files. Find every way such a file can yield a wrong verdict or an unexplained failure, and close it at the import boundary. No new materiality features.

## Result: three silent wrong-verdict paths closed, twelve bare `500` crashes replaced by row-level `422`/`409` errors, Swedish Excel exports now import correctly. 215/215 backend tests.

Why this gate: Gate 32 found a false `IMMATERIAL` that only non-UTC timestamps could trigger. Every dataset in the repo is UTC, so nothing had ever exercised it. The engine was red-teamed in Gate 30, but the import path had only ever seen our own well-formed data.

---

## 1. Method

A probe script uploaded 31 realistic CSV variants through the real API (`POST /api/incidents/{id}/cases/import`, then `/analyze`), one fresh in-memory database each, and recorded what came out. Each probe then became a permanent API-level regression test in `tests/api/test_gate33_import.py` (21 tests; several probes share one). For the three wrong-verdict fixes, the fix was backed out and the tests confirmed to fail again before being restored.

## 2. Findings

| # | Severity | Input | Before | After |
|---|----------|-------|--------|-------|
| 1 | **BLOCKER** | 20.3 **mg/dL** case, numeric rule with no `unit` | **`IMMATERIAL`** | `NON_REPLAYABLE` ("rule has no documented unit") |
| 2 | **BLOCKER** | Row with analyte **Na** in a potassium incident | `MATERIAL` (a different value would give `IMMATERIAL`) | `422`: analyte does not match |
| 3 | **HIGH** | Case timestamp **outside the incident's affected period** | `MATERIAL` | `422`: outside the affected period |
| 4 | **HIGH** | Timestamp **without UTC offset** (`2026-02-01 10:30`), which is how Swedish LIS exports write local time | Silently taken as UTC (1-2 h off) | `422` unless `?timezone=Europe/Stockholm`; then converted, with DST-ambiguous times rejected |
| 5 | **HIGH** | `inf` as value | Imported; JSON showed `null`; `INDETERMINATE` | `422` |
| 6 | MEDIUM | Semicolon-delimited file, decimal comma, `NaN`, empty value, `<2.0`, `>10`, `DD/MM/YYYY`, duplicate `case_id` in the file, empty `case_id`, empty file, cp1252/latin-1 encoding | `500 Internal Server Error`, no explanation | `422` listing every problem by line, or accepted where the input is unambiguous (see §3) |
| 7 | MEDIUM | Re-importing existing case ids | `500` (database integrity error) | `409` naming the id and the incident that owns it |
| 8 | LOW | Trailing whitespace in `historical_output` or `historical_rule_id` | `NON_REPLAYABLE` (read as an undocumented override) | Stripped, evaluated normally |

**Not a finding:** `historical_output` in a different case (`high` vs `HIGH`) is still `NON_REPLAYABLE`. Labels are defined by the rule and aren't assumed to be case-insensitive, so this is intentional: it fails closed, and the reason names the mismatch.

### 2.1 Finding 1 reverses a Gate 30 decision

Gate 30 (§1.2) added `HistoricalRule.unit` and, "for backward compatibility with rules that predate this field", skipped the unit check when `unit` is `None`. Its test `test_rule_without_declared_unit_still_evaluates_normally` asserted that a **mg/dL** case against such a rule came out **`IMMATERIAL`**, which is the exact false verdict §1.2 set out to prevent. The API's own example rule payload had no `unit`, so any partner posting a rule the documented way got no protection.

All rules in `sample_data/` already declare `mmol/L`, so the only thing that needed changing was test fixtures. `analysis_service._unit_mismatch_reason()` now returns `NON_REPLAYABLE` for an `interval`/`threshold` rule with no unit. The Gate 30 test was inverted and renamed to `test_numeric_rule_without_declared_unit_fails_closed`. Conjunction rules are unaffected, since they already have no evaluator and return `INDETERMINATE`.

## 3. What the importer now accepts

`app/services/import_service.py` was rewritten on the standard `csv` module instead of pandas. With default settings, pandas silently turns `NaN`, `n/a` and blank cells into NaN floats, and that turned out to be the Gate 30 blank-cell injection path. The rules:

- **All-or-nothing.** Every row is validated first. Any problem means nothing is stored, and the response lists every problem by line number, so a user fixes the file in one pass.
- **Delimiter:** `;` when the header has semicolons and no commas, otherwise `,`. **Decimal comma** only in semicolon files, because in a comma file `1,234` may be a thousands separator. That would be a silent 1000× error, and the undocumented-override check doesn't reliably catch it.
- **Encoding:** UTF-8 (BOM stripped), falling back to Windows-1252.
- **Timestamps:** ISO 8601. Without an offset they need `?timezone=` (IANA). Local times that don't exist or occur twice at a DST switch are rejected. `DD/MM/YYYY` is rejected rather than guessed.
- **Values:** plain decimals only. No NaN/inf, no thousands separators, and no censored values.
- **Analyte** must equal the incident's analyte (case-insensitive), and **timestamp** must fall inside `[affected_start, affected_end]`.
- `scripts/seed_demo_incident.py` now prints the row errors instead of urllib's bare "HTTP Error 422".

Live check, Docker stack: a semicolon file with `6,27`, `mmol/l` and local time `2026-02-02 10:30`, imported with `?timezone=Europe/Stockholm`, stored `6.27` at `2026-02-02T09:30:00Z`. The canonical demo and all Gate 30 datasets still seed, and the demo totals are unchanged (262 / 638 / 50 / 50).

## 4. Tests and performance

- **Backend:** 215/215 (194 at Gate 32 + 21 in `tests/api/test_gate33_import.py`). Existing import tests were moved to the new signature, which is `parse_cases_csv(data: bytes, incident, naive_timezone)`. Gate 30's blank-cell test now asserts the row is rejected at import, where before it only asserted that the engine survived NaN. The engine-level NaN guards keep their own tests.
- **Backout verification:** disabling the unit check fails 2 tests. Disabling the analyte check and the affected-period check fails their 2 tests.
- **Scale** (`scripts/gate31_scale_test.py`): importing 50,000 cases took 6.45 s, against 6.06 s at Gate 31, with analysis and pages unchanged. Parsing alone is 0.23 s for 50,000 rows (4.1 MB). Most of the difference is the new existing-case-id check.

## 5. Known limitations (not fixed)

- ~~**Censored values are rejected, not modeled.** A partner has to remove or resolve `<2.0` rows before import, and they then disappear from the incident's totals. Modeling them as one-sided intervals would be a new engine feature.~~ Changed afterwards: censored values are imported with their sign and always classified `NON_REPLAYABLE` for manual review, so they stay in the incident's totals. They are still not modeled as intervals.
- ~~**Case ids are global primary keys** (Gate 30 finding 7). A collision is now a clear `409`, but two incidents still can't share `P0001`.~~ Fixed afterwards: case ids are unique per incident and the per-case routes moved under `/api/incidents/{id}/cases/{case_id}`.
- ~~**No upload UI.** Import is API or seed script only, so the row errors reach the user as JSON or as terminal output.~~ Added afterwards: the incident page links to an import page (`/incidents/{id}/import`) that shows row errors as a table (see `docs/DEMO_WALKTHROUGH.md` step 12).
- ~~`pandas` is no longer imported anywhere in `app/` but is still pinned in `requirements.txt`.~~ Removed afterwards, together with its only-transitive dependencies (numpy, python-dateutil, six). The backend image shrank from 527 MB to 337 MB. `zoneinfo` uses the base image's system tzdata.

## Final verdict

### `READY_FOR_PARTNER_DATA`

A partner's own export will now either import faithfully, or be rejected with a line-by-line explanation of what to fix. It can no longer be silently reinterpreted into a verdict. The three paths that produced a wrong verdict without warning (unitless rule, foreign analyte, case outside the affected period) are closed, and tests guard them that fail when the fix is removed.
