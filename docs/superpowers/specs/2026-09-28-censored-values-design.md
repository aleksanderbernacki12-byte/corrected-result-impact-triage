# Censored Values — Design

Date: 2026-09-28
Status: approved
Builds on: Gate 33 import hardening, which rejects any `original_value` starting with `<`, `>`, `≤` or `≥`.

## Goal

A case whose original value was reported as censored (below or above a reporting limit, such as `<2.0` or `>100`) is imported instead of stopping the whole file, and is always classified `NON_REPLAYABLE` with a reason that asks for manual review. The case stays visible in the results and the export, so the lab knows it exists. It can never be judged `IMMATERIAL` from a limit value.

## Scope

In scope:
- storing the censoring sign next to the limit value;
- accepting censored values at CSV import;
- a fail-closed check in the analysis;
- display in the case table, case detail, evidence package and results CSV;
- keeping the demo walkthrough's documented errors and result mix unchanged.

Out of scope:
- evaluating a censored value as an interval (option B, rejected for now: it changes the red-team-tested engine core and is where a false `IMMATERIAL` could slip in; it can be built on top of this later if the pilot shows censored values are common).

## Data model

- `HistoricalCase.censoring: Literal["<", "<=", ">", ">="] | None = None`.
- `original_value` keeps the number. `<2.0` is stored as `censoring="<"`, `original_value=2.0`.
- A nullable `censoring` column on `historical_cases`, added by Alembic migration `0004_case_censoring`. Existing rows get `NULL` and behave exactly as before.
- The case API returns the field next to `original_value`. (Cases are only created through CSV import.)

## Import

- A value that starts with `<`, `<=`, `>`, `>=`, `≤` or `≥` is accepted. `≤` and `≥` are stored as `<=` and `>=`. Whitespace between the sign and the number is allowed (`< 2.0`).
- The number after the sign follows today's rules: decimal commas only in semicolon-separated files, and no NaN, inf or thousands separators.
- A sign without a valid number after it (`<`, `<abc`, `<<2`, `<=>2`) is an import error, and nothing is imported.

## Analysis

- `analyze_case` checks censoring first, before the unit, validity window and override checks. A censored case gets `NON_REPLAYABLE` from `analysis_service` with the reason: `Original value '<2.0' is censored (below/above a reporting limit); it can't be replayed as an exact value - review manually`.
- The engine (`threshold`, `interval`, `evaluator`) is not changed. The limit value never reaches the override check or a relative correction.
- `historical_rule_id` is still recorded on the result when the case names a rule, as with the other fail-closed reasons.

## Display and export

- A single formatter renders a case value as written, e.g. `<2.0`, and is used everywhere a value is shown.
- Case table and case detail: `<2.0 mmol/L`. The correction domain shows `—` for a censored case, because a relative correction computed from the limit value would look like a real range.
- Evidence package: `original` is `{field: "<2.0"}` for a censored case, and `correction_domain` is `null`.
- Results CSV: `original_value` is `<2.0` and `correction_domain` is empty. (Changed afterwards: `original_value` stays numeric, `2.0`, and the sign goes in a separate `censoring` column, so a script can read the column as numbers.) Spreadsheet formula protection is unaffected, since `<` and `>` are not formula triggers.

## Demo walkthrough

`sample_data/import_examples/potassium_demo_upload_with_errors.csv` line 7 changes from `<3,0` to `3,0 H`, which is still an import error ("not a plain decimal number"). The documented three errors, their line numbers and the corrected file's result mix stay the same. `docs/DEMO_WALKTHROUGH.md` row 7 is updated to match.

## Verification

- Import tests: every sign variant, a decimal comma after a sign, whitespace after the sign, and each invalid form.
- Analysis tests: a censored case is `NON_REPLAYABLE` for exact, interval and relative-interval corrections, including one where the limit value would have given `IMMATERIAL`. The check is reverted once to confirm the test fails.
- Evidence package and results CSV tests for a censored case.
- Migration test: `0004` upgrades a database at `0003` with existing cases, which get `censoring = NULL`.
- The demo walkthrough tests still pass.
- Dry run from a clean clone in the browser: import a file with `<3,0`, analyze, see `NON_REPLAYABLE` with the reason in the table, the case detail and the export.
