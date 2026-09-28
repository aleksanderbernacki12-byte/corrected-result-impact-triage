# Censored Values Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Import censored original values (`<2.0`, `>100`) instead of rejecting the file, and always classify those cases `NON_REPLAYABLE` for manual review.

**Architecture:** A nullable `censoring` sign is stored next to the unchanged numeric `original_value`. `analyze_case` checks it before anything else, so the engine never sees a limit value as an exact value. Display and export use one `reported_value` property (backend) and one `formatCaseValue` helper (frontend).

**Tech Stack:** FastAPI, Pydantic 2, SQLAlchemy 2, Alembic, SQLite, pytest; Next.js 16 (TypeScript).

Spec: `docs/superpowers/specs/2026-09-28-censored-values-design.md`

Commands run from `backend/` use `.venv/bin/pytest`. Work on a branch: `git checkout -b censored-values`.

---

### Task 1: Store the censoring sign

**Files:**
- Modify: `backend/app/domain/models.py` (`HistoricalCase`, `EvidencePackage.original`)
- Modify: `backend/app/db/models.py` (`HistoricalCaseORM`)
- Modify: `backend/app/services/incident_service.py` (`_case_to_orm`, `_case_from_orm`)
- Create: `backend/migrations/versions/0004_case_censoring.py`
- Test: `backend/tests/test_migrations.py`, `backend/tests/test_domain_models.py`

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_migrations.py`:

```python
def test_upgrading_from_0003_keeps_existing_cases_uncensored(tmp_path):
    url = _database_url(tmp_path, "at_0003.db")
    command.upgrade(alembic_config(url), "0003_users_sessions")
    engine = make_engine(url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO historical_cases (id, incident_id, patient_ref, timestamp, analyte, original_value, "
                "unit, instrument_id, historical_output) "
                "VALUES ('P1', 'INC-1', 'P1', '2026-01-10 10:00:00.000000', 'K', 4.4, 'mmol/L', 'A-7', 'ROUTINE')"
            )
        )

    migrate(url)

    with engine.connect() as connection:
        row = connection.execute(text("SELECT original_value, censoring FROM historical_cases")).one()
    assert tuple(row) == (4.4, None)
```

Append to `backend/tests/test_domain_models.py` (add the imports it needs at the top: `from datetime import datetime, timezone`, `import pytest`, `from pydantic import ValidationError`, `from app.domain.models import HistoricalCase` if absent):

```python
def _case_with(**overrides) -> HistoricalCase:
    fields = dict(
        id="P1",
        incident_id="INC-1",
        patient_ref="P1",
        timestamp=datetime(2026, 1, 10, 10, tzinfo=timezone.utc),
        analyte="K",
        original_value=2.0,
        unit="mmol/L",
        instrument_id="A-7",
        historical_output="LOW",
    )
    fields.update(overrides)
    return HistoricalCase(**fields)


def test_reported_value_is_the_plain_number_when_not_censored():
    assert _case_with().reported_value == 2.0


def test_reported_value_carries_the_censoring_sign():
    assert _case_with(censoring="<").reported_value == "<2.0"
    assert _case_with(censoring=">=", original_value=100.0).reported_value == ">=100.0"


def test_only_known_censoring_signs_are_accepted():
    with pytest.raises(ValidationError):
        _case_with(censoring="≤")
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd backend && .venv/bin/pytest tests/test_migrations.py tests/test_domain_models.py -q`
Expected: FAIL (no `censoring` column; `reported_value` / `censoring` unknown).

- [ ] **Step 3: Implement**

`backend/app/domain/models.py`, in `HistoricalCase` (add `Literal` to the `typing` import):

```python
    analyte: str
    original_value: float
    # Set when the lab reported only a limit, e.g. "<2.0": original_value is
    # then the limit, not a measured value.
    censoring: Literal["<", "<=", ">", ">="] | None = None
    unit: str
```

and at the end of `HistoricalCase`:

```python
    @property
    def reported_value(self) -> float | str:
        """The value as the lab reported it: the number, or e.g. '<2.0'."""
        if self.censoring is None:
            return self.original_value
        return f"{self.censoring}{self.original_value}"
```

`EvidencePackage.original: dict[str, float | str]`.

`backend/app/db/models.py`, in `HistoricalCaseORM` after `original_value`:

```python
    censoring: Mapped[str | None] = mapped_column(String, nullable=True)
```

`backend/app/services/incident_service.py`: add `censoring=case.censoring,` to `_case_to_orm` and `censoring=orm.censoring,` to `_case_from_orm`, each after `original_value`.

`backend/migrations/versions/0004_case_censoring.py`:

```python
"""Censoring sign for original values reported as a limit, e.g. <2.0."""

import sqlalchemy as sa
from alembic import op

revision = "0004_case_censoring"
down_revision = "0003_users_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("historical_cases") as batch:
        batch.add_column(sa.Column("censoring", sa.String(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("historical_cases") as batch:
        batch.drop_column("censoring")
```

- [ ] **Step 4: Run the tests**

Run: `cd backend && .venv/bin/pytest tests/test_migrations.py tests/test_domain_models.py tests/test_incident_service.py -q`
Expected: PASS, including `test_migrations_match_the_orm_models`.

- [ ] **Step 5: Commit**

```bash
git add backend/app/domain/models.py backend/app/db/models.py backend/app/services/incident_service.py backend/migrations/versions/0004_case_censoring.py backend/tests/test_migrations.py backend/tests/test_domain_models.py
git commit -m "Store a censoring sign so a reporting limit is never mistaken for a measured value"
```

---

### Task 2: Censored cases are NON_REPLAYABLE

**Files:**
- Modify: `backend/app/services/analysis_service.py` (`analyze_case`)
- Test: `backend/tests/test_analysis_service.py`

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_analysis_service.py` (add `ExactCorrection, RelativeIntervalCorrection` to the corrections import and `import pytest` if absent):

```python
@pytest.mark.parametrize(
    "correction",
    [
        ExactCorrection(corrected_value=4.0),
        IntervalCorrection(low=3.9, high=4.2),
        RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
    ],
)
def test_a_censored_case_is_never_replayed(correction):
    # As an exact 4.4 every one of these would be IMMATERIAL ROUTINE.
    case = _case(original_value=4.4, censoring="<")

    result = analyze_case(case=case, incident=_incident(correction), historical_rules=[_potassium_rule()])

    assert result.status == MaterialityStatus.NON_REPLAYABLE
    assert "'<4.4' is censored" in result.reason
    assert "review manually" in result.reason
    assert result.historical_rule_id == "RULE-K-V3"
    assert result.evaluator == "analysis_service"


def test_a_censored_case_without_a_rule_is_still_reported_as_censored():
    case = _case(original_value=10.0, censoring=">", historical_rule_id=None)

    result = analyze_case(case=case, incident=_incident(), historical_rules=[_potassium_rule()])

    assert result.status == MaterialityStatus.NON_REPLAYABLE
    assert "censored" in result.reason
    assert result.historical_rule_id is None
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd backend && .venv/bin/pytest tests/test_analysis_service.py -q -k censored`
Expected: FAIL (status IMMATERIAL / reason without "censored").

- [ ] **Step 3: Implement**

In `backend/app/services/analysis_service.py`, add:

```python
def _censored_reason(case: HistoricalCase) -> str | None:
    if case.censoring is None:
        return None
    return (
        f"Original value '{case.reported_value}' is censored (below/above a reporting limit); "
        f"it can't be replayed as an exact value - review manually"
    )
```

and restructure the start of `analyze_case` so censoring is checked first and does not require a rule:

```python
    rule_registry = {rule.id: rule for rule in historical_rules}
    rule = _resolve_rule(case, rule_registry)

    fail_closed_reason = _censored_reason(case)
    if fail_closed_reason is None and rule is not None:
        fail_closed_reason = (
            _unit_mismatch_reason(rule, case)
            or _outside_validity_window_reason(rule, case)
            or _undocumented_override_reason(rule, case)
        )
    if fail_closed_reason is not None:
        result = MaterialityResult(
            status=MaterialityStatus.NON_REPLAYABLE,
            reason=fail_closed_reason,
            evaluator=DISPATCH_EVALUATOR_NAME,
            evaluator_version=DISPATCH_EVALUATOR_VERSION,
        )
        return AnalysisResult(
            id=str(uuid4()),
            incident_id=incident.id,
            case_id=case.id,
            historical_rule_id=rule.id if rule is not None else None,
            correction_hash=hash_correction(incident.correction),
            created_at=datetime.now(timezone.utc),
            **result.model_dump(),
        )
```

- [ ] **Step 4: Run the tests, then revert-check**

Run: `cd backend && .venv/bin/pytest tests/test_analysis_service.py -q`
Expected: PASS.

Revert-check: temporarily make `_censored_reason` return `None` unconditionally, run `-k censored`, confirm all four tests FAIL, restore.

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/analysis_service.py backend/tests/test_analysis_service.py
git commit -m "Route censored cases to manual review before any rule check can treat the limit as exact"
```

---

### Task 3: Accept censored values at import

**Files:**
- Modify: `backend/app/services/import_service.py`
- Modify: `sample_data/import_examples/potassium_demo_upload_with_errors.csv` (line 7)
- Modify: `docs/DEMO_WALKTHROUGH.md` (row 7), `README.md` (Values rule), `docs/GATE_33_REPORT.md` (limitation)
- Test: `backend/tests/test_import_service.py`, `backend/tests/api/test_gate33_import.py`, `backend/tests/api/test_import_examples.py`

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_import_service.py` (add `import pytest` and `from app.services.import_service import CaseImportError` if absent):

```python
@pytest.mark.parametrize(
    ("raw", "censoring", "value"),
    [
        ("<2.0", "<", 2.0),
        ("<=2.0", "<=", 2.0),
        ("≤2.0", "<=", 2.0),
        (">100", ">", 100.0),
        (">=100", ">=", 100.0),
        ("≥100", ">=", 100.0),
        ("< 2.0", "<", 2.0),
    ],
)
def test_censored_values_are_imported_with_their_sign(raw, censoring, value):
    cases = parse_cases_csv(_csv(f"P001,2026-01-10T10:10:00Z,K,{raw},mmol/L,ANALYZER-7,M1,RULE-K-V3,LOW"), incident=_incident())

    assert (cases[0].censoring, cases[0].original_value) == (censoring, value)


def test_a_censored_value_may_use_a_decimal_comma_in_a_semicolon_file():
    data = (
        "case_id;timestamp;analyte;original_value;unit;instrument_id;historical_output\n"
        "P001;2026-01-10T10:10:00Z;K;<3,0;mmol/L;ANALYZER-7;LOW\n"
    ).encode()

    cases = parse_cases_csv(data, incident=_incident())

    assert (cases[0].censoring, cases[0].original_value) == ("<", 3.0)


def test_uncensored_values_have_no_censoring():
    cases = parse_cases_csv(_csv("P001,2026-01-10T10:10:00Z,K,4.4,mmol/L,ANALYZER-7,M1,RULE-K-V3,ROUTINE"), incident=_incident())

    assert cases[0].censoring is None


@pytest.mark.parametrize("raw", ["<", "<abc", "<<2", "<=>2", ">nan", "<1e"])
def test_a_sign_without_a_plain_number_is_rejected(raw):
    with pytest.raises(CaseImportError) as error:
        parse_cases_csv(_csv(f"P001,2026-01-10T10:10:00Z,K,{raw},mmol/L,ANALYZER-7,M1,RULE-K-V3,LOW"), incident=_incident())

    assert f"original_value '{raw}' is not a plain decimal number" in error.value.errors[0]
```

In `backend/tests/api/test_gate33_import.py`, replace `test_censored_values_are_rejected` with:

```python
def test_censored_values_are_imported_and_sent_to_manual_review(client):
    _setup(client)

    response = _import_rows(client, _row(case_id="LO", value="<2.0", output="LOW"), _row(case_id="HI", value=">10", output="CRITICAL"))

    assert response.status_code == 201
    assert [(case["censoring"], case["original_value"]) for case in response.json()] == [("<", 2.0), (">", 10.0)]
    results = client.post("/api/incidents/INC-K-001/analyze").json()
    assert {result["status"] for result in results} == {"NON_REPLAYABLE"}
    assert all("censored" in result["reason"] for result in results)
```

In `backend/tests/api/test_import_examples.py`, change `assert "censored" in errors[0]` to:

```python
    assert "original_value '3,0 H' is not a plain decimal number" in errors[0]
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd backend && .venv/bin/pytest tests/test_import_service.py tests/api/test_gate33_import.py tests/api/test_import_examples.py -q`
Expected: FAIL (censored values still rejected; example file still has `<3,0`).

- [ ] **Step 3: Implement**

In `backend/app/services/import_service.py`, replace the comment and `_CENSORED_PREFIXES`:

```python
# Deliberately narrower than float(): no nan/inf and no thousands separators -
# each would otherwise reach the engine as a number that doesn't mean what the
# lab reported.
_PLAIN_NUMBER = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?")
_DECIMAL_COMMA_NUMBER = re.compile(r"[+-]?\d+,\d+")
# Longest sign first, so "<=2" isn't read as "<" followed by "=2".
_CENSORING = re.compile(r"(<=|>=|<|>|≤|≥)\s*(.*)", re.DOTALL)
_CENSORING_SIGNS = {"≤": "<=", "≥": ">="}
```

Replace `_parse_value`:

```python
def _parse_value(raw: str, decimal_comma_allowed: bool) -> tuple[str | None, float] | str:
    """Returns (censoring sign, value), or an error message."""
    if raw == "":
        return "original_value is empty"
    censoring = None
    number = raw
    censored = _CENSORING.fullmatch(raw)
    if censored is not None:
        censoring = _CENSORING_SIGNS.get(censored.group(1), censored.group(1))
        number = censored.group(2)
    if decimal_comma_allowed and _DECIMAL_COMMA_NUMBER.fullmatch(number):
        number = number.replace(",", ".")
    if not _PLAIN_NUMBER.fullmatch(number):
        return f"original_value '{raw}' is not a plain decimal number"
    return censoring, float(number)
```

In `parse_cases_csv`, change the value handling:

```python
        parsed_value = _parse_value(fields["original_value"], decimal_comma_allowed=delimiter == ";")
        if isinstance(parsed_value, str):
            row_errors.append(parsed_value)
```

```python
        assert isinstance(parsed_value, tuple) and isinstance(timestamp, datetime)
        censoring, value = parsed_value
```

and pass `original_value=value, censoring=censoring,` to `HistoricalCase(...)`.

Example file, line 7 of `sample_data/import_examples/potassium_demo_upload_with_errors.csv`:

```
U006;2026-02-02 13:10;K;3,0 H;mmol/L;ANALYZER-DEMO-7;METHOD-K-01;RULE-K-DEMO-V3;LOW
```

`docs/DEMO_WALKTHROUGH.md` row 7:

```markdown
| 7 | original_value '3,0 H' is not a plain decimal number — the analyzer's flag was exported into the value cell |
```

`README.md`, the Values rule:

```markdown
- **Values:** plain decimal numbers only - no `NaN`/`inf`. A censored value
  such as `<2.0` or `>100` is imported with its sign, but it can't be
  replayed as an exact value, so its case is always `NON_REPLAYABLE` and
  left for manual review.
```

`docs/GATE_33_REPORT.md`, the censored limitation becomes:

```markdown
- ~~**Censored values are rejected, not modeled.** A partner has to remove or resolve `<2.0` rows before import, and they then disappear from the incident's totals. Modeling them as one-sided intervals would be a new engine feature.~~ Changed afterwards: censored values are imported with their sign and always classified `NON_REPLAYABLE` for manual review, so they stay in the incident's totals. They are still not modeled as intervals.
```

- [ ] **Step 4: Run the tests**

Run: `cd backend && .venv/bin/pytest tests/test_import_service.py tests/api -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/import_service.py backend/tests/test_import_service.py backend/tests/api/test_gate33_import.py backend/tests/api/test_import_examples.py sample_data/import_examples/potassium_demo_upload_with_errors.csv docs/DEMO_WALKTHROUGH.md README.md docs/GATE_33_REPORT.md
git commit -m "Import censored values instead of dropping the file, so they stay in the incident's totals"
```

---

### Task 4: Evidence package and results CSV

**Files:**
- Modify: `backend/app/services/evidence_service.py` (`build_evidence_package`, `export_results_csv`)
- Test: `backend/tests/test_evidence_service.py`

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_evidence_service.py` (add `RelativeIntervalCorrection` to the corrections import):

```python
def _censored_entry():
    result = _analysis_result(status=MaterialityStatus.NON_REPLAYABLE, reason="censored", witness=None, evaluator="analysis_service")
    case = _case().model_copy(update={"original_value": 2.0, "censoring": "<"})
    incident = _incident(RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5))
    return result, case, build_evidence_package(result=result, case=case, incident=incident, rule=_rule())


def test_evidence_for_a_censored_case_shows_the_value_as_reported_and_no_domain():
    _, _, package = _censored_entry()

    assert package.original == {"potassium": "<2.0"}
    assert package.correction_domain is None


def test_export_writes_a_censored_value_as_reported_with_no_domain():
    row = next(csv.DictReader(io.StringIO(export_results_csv([_censored_entry()]))))

    assert row["original_value"] == "<2.0"
    assert row["correction_domain"] == ""
```

- [ ] **Step 2: Run to verify they fail**

Run: `cd backend && .venv/bin/pytest tests/test_evidence_service.py -q -k censored`
Expected: FAIL (`original` is `{"potassium": 2.0}`, domain `[1.5, 1.8]`).

- [ ] **Step 3: Implement**

In `build_evidence_package`:

```python
    resolve_domain = getattr(incident.correction, "resolve_domain", None)
    correction_domain = None
    # A relative correction applied to a reporting limit would look like a real range.
    if resolve_domain is not None and case.censoring is None:
        lo, hi = resolve_domain(case.original_value)
        correction_domain = {field_name: [lo, hi]}
```

and `original={field_name: case.reported_value},`.

In `export_results_csv`: `"original_value": case.reported_value,`.

- [ ] **Step 4: Run the tests**

Run: `cd backend && .venv/bin/pytest tests/test_evidence_service.py tests/api/test_analysis_api.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/evidence_service.py backend/tests/test_evidence_service.py
git commit -m "Show censored values as reported in evidence and export, without a misleading correction range"
```

---

### Task 5: Frontend display

**Files:**
- Modify: `frontend/lib/types.ts` (`HistoricalCase`, evidence `original`)
- Modify: `frontend/lib/correction.ts` (add `formatCaseValue`)
- Modify: `frontend/components/CaseTable.tsx`, `frontend/components/CaseDetail.tsx`
- Modify: `frontend/app/incidents/[incidentId]/import/page.tsx` (column hint)

- [ ] **Step 1: Types**

In `HistoricalCase`, after `original_value: number;`:

```ts
  censoring: "<" | "<=" | ">" | ">=" | null;
```

Evidence: `original: Record<string, number | string>;`.

- [ ] **Step 2: Formatter**

Append to `frontend/lib/correction.ts` (import `HistoricalCase` in the type import):

```ts
// Mirrors HistoricalCase.reported_value: "<2" when the lab only reported a limit.
export function formatCaseValue(historicalCase: Pick<HistoricalCase, "original_value" | "censoring">): string {
  return `${historicalCase.censoring ?? ""}${historicalCase.original_value}`;
}
```

- [ ] **Step 3: Components**

`CaseTable.tsx`:

```tsx
          // A relative correction applied to a reporting limit would look like a real range.
          const domain = c.censoring ? null : resolveCorrectionDomain(incident.correction, c.original_value);
```

```tsx
                {formatCaseValue(c)} {c.unit}
```

`CaseDetail.tsx`: `<Field label="Original value" value={formatCaseValue(caseRecord)} />`. The correction domain already comes from the evidence package, which is `null` for a censored case.

Import page hint: after the column list, add the sentence `A censored value such as <2.0 is imported, and its case is left for manual review.` to the existing help text.

- [ ] **Step 4: Type check and lint**

Run: `cd frontend && npx tsc --noEmit && npm run lint`
Expected: no errors.

- [ ] **Step 5: Commit**

```bash
git add frontend/lib/types.ts frontend/lib/correction.ts frontend/components/CaseTable.tsx frontend/components/CaseDetail.tsx "frontend/app/incidents/[incidentId]/import/page.tsx"
git commit -m "Show censored values as reported and hide the correction range derived from a limit"
```

---

### Task 6: Full suite and dry run

- [ ] **Step 1:** `cd backend && .venv/bin/pytest -q` — expect everything to pass (334 + new).
- [ ] **Step 2:** Dry run from a clean clone with Docker Compose (`TLS_MODE=internal`, local restic repository): sign in, create the demo incident, import a semicolon file with a `<3,0` row using Europe/Stockholm, analyze. Check in the browser: the table shows `<3.0 mmol/L`, correction domain `—`, status `NON_REPLAYABLE` with the censored reason; case detail shows the same; the results CSV has `<3.0` and an empty `correction_domain`. Also run the walkthrough's error file and confirm the three documented errors.
- [ ] **Step 3:** Update `docs/GATE_34_REPORT.md` addendum with one line: censored values are imported and routed to manual review.
- [ ] **Step 4:** Commit the report line, merge `censored-values` into `main` locally, delete the branch.
