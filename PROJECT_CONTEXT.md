# Corrected Result Impact Triage
## Project Context and Technical Specification

## 1. Project purpose

Build a working MVP of a system for retrospective analysis of corrected laboratory results.

The system addresses this operational problem:

> A laboratory discovers that previously released test results were incorrect or unreliable. Many historical reports may be affected, but only a subset may actually require expert or clinical review.

The product should help determine:

- which historical cases are affected;
- which cases could have changed a downstream classification or decision after correction;
- which cases can be shown to remain unchanged;
- which cases cannot be determined because historical information is missing.

The system must be retrospective and read-only in v0.1.

It must NOT:
- make patient-care recommendations;
- alter clinical records;
- automatically trigger clinical action;
- claim that a clinical decision is correct;
- classify a case as safe merely because no counterexample was found by an incomplete method.

The MVP is a technical proof-of-concept for historical review triage.

---

# 2. Core product concept

Working product name:

**Corrected Result Impact Triage**

Underlying technical concept:

**Decision Materiality Engine**

The system distinguishes between:

### Affected
The historical result depended on data involved in a correction incident.

and:

### Materially affected
The corrected value could change the historical rule, classification, threshold outcome, or other modeled decision.

This distinction is the core of the product.

---

# 3. Core formal model

For a historical decision `d`:

- `x_original` = original historical input
- `C(x)` = set of admissible corrected values
- `D_v(x)` = decision semantics that applied historically
- `D_original` = historical decision output

Materiality asks:

```text
Does there exist any corrected value x' in C(x)
such that:

D_v(x') != D_original
```

Formally:

```text
MATERIAL if:
exists x' in C(x) such that D_v(x') != D_original

IMMATERIAL if:
for all x' in C(x), D_v(x') == D_original

INDETERMINATE if:
the engine cannot soundly prove either result

NON_REPLAYABLE if:
historical decision semantics are unavailable
```

Important invariant:

```text
No counterexample found
DOES NOT automatically mean
IMMATERIAL
```

IMMATERIAL may only be emitted when the evaluator is complete for that decision type and correction-domain type.

---

# 4. Required result statuses

The system must use exactly these primary statuses:

```text
MATERIAL
IMMATERIAL
INDETERMINATE
NON_REPLAYABLE
```

Optional internal statuses may exist, but the external API/UI should map to these four.

## MATERIAL

At least one admissible corrected state changes the historical result.

Should include a witness/counterexample when possible.

Example:

```json
{
  "status": "MATERIAL",
  "reason": "Correction domain crosses historical HIGH threshold",
  "witness": {
    "potassium": 4.9
  }
}
```

---

## IMMATERIAL

All admissible corrected values preserve the historical output.

Must contain evidence explaining why the engine can certify invariance.

Example:

```json
{
  "status": "IMMATERIAL",
  "reason": "All corrected values remain in the historical routine interval",
  "certificate": {
    "domain": [3.9, 4.2],
    "historical_interval": [3.5, 5.0]
  }
}
```

---

## INDETERMINATE

The system has relevant historical information but the current evaluator cannot soundly prove materiality or invariance.

Examples:
- unsupported nonlinear rule;
- ambiguous correction domain;
- unsupported correlation;
- incomplete verifier.

---

## NON_REPLAYABLE

Historical decision semantics cannot be reconstructed.

Examples:
- historical rule version missing;
- reference interval unavailable;
- analyzer/method context unavailable;
- human override not documented.

---

# 5. MVP technical scope

Version 0.1 should deliberately be narrow.

Support:

## Correction domain types

### ExactCorrection

```text
corrected_value = 4.8
```

### IntervalCorrection

```text
corrected_value in [4.7, 5.0]
```

### RelativeIntervalCorrection

Example:

```text
corrected_value = original_value - [0.2, 0.5]
```

### CategoricalCorrection

Example:

```text
corrected_category in {"SE", "NO"}
```

Do NOT build arbitrary symbolic mathematics yet.

---

# 6. Historical decision types

Support these decision semantics first.

## ThresholdRule

Example:

```text
HIGH if potassium > 5.0
```

Possible representation:

```json
{
  "type": "threshold",
  "field": "potassium",
  "operator": ">",
  "threshold": 5.0,
  "true_label": "HIGH",
  "false_label": "NORMAL"
}
```

---

## IntervalRule

Example:

```text
LOW      if x < 3.5
ROUTINE  if 3.5 <= x <= 5.0
HIGH     if x > 5.0
```

---

## ConjunctionRule

Example:

```text
REVIEW if:
potassium > 5.0
AND
creatinine > 120
```

---

## CategoricalRule

Example:

```text
if specimen_type == "arterial":
    threshold = 5.2
else:
    threshold = 5.0
```

---

# 7. Evaluator contract

There should be one stable evaluator API.

Conceptually:

```python
result = evaluate_materiality(
    historical_decision=decision,
    correction=correction,
    original_input=original_input,
)
```

Return:

```python
MaterialityResult(
    status="MATERIAL",
    reason="...",
    witness={...},
    certificate=None,
    evaluator="threshold_interval_v1",
)
```

Recommended Python model:

```python
class MaterialityStatus(str, Enum):
    MATERIAL = "MATERIAL"
    IMMATERIAL = "IMMATERIAL"
    INDETERMINATE = "INDETERMINATE"
    NON_REPLAYABLE = "NON_REPLAYABLE"
```

and:

```python
class MaterialityResult(BaseModel):
    status: MaterialityStatus
    reason: str
    witness: dict | None = None
    certificate: dict | None = None
    evaluator: str
    evaluator_version: str
```

---

# 8. System architecture

Recommended MVP stack:

## Backend

Python 3.12+

FastAPI

Pydantic

SQLAlchemy

SQLite for local development

PostgreSQL-ready design

Pandas for imports

Pytest

---

## Frontend

Next.js or React

TypeScript

Simple component library such as:
- shadcn/ui
- MUI
- Chakra

Do not over-engineer UI.

---

## Deployment

Docker Compose

Services:

```text
frontend
backend
database
```

For local MVP SQLite may replace database container.

---

# 9. Suggested repository structure

```text
corrected-result-impact-triage/

  README.md
  PROJECT_CONTEXT.md

  backend/
    app/
      main.py

      api/
        incidents.py
        cases.py
        rules.py
        analysis.py

      domain/
        models.py
        enums.py
        corrections.py
        rules.py
        results.py

      engine/
        evaluator.py
        threshold.py
        interval.py
        conjunction.py
        categorical.py

      services/
        import_service.py
        incident_service.py
        analysis_service.py
        evidence_service.py

      db/
        models.py
        session.py

      schemas/
        incident.py
        case.py
        rule.py
        analysis.py

    tests/
      test_threshold.py
      test_interval.py
      test_conjunction.py
      test_demo_incident.py

    requirements.txt
    Dockerfile

  frontend/
    app/
      incidents/
      cases/
      dashboard/

    components/
      IncidentSummary.tsx
      CaseTable.tsx
      CaseDetail.tsx
      EvidencePanel.tsx
      StatusBadge.tsx

    lib/
      api.ts
      types.ts

    package.json
    Dockerfile

  sample_data/
    potassium_incident.csv
    historical_rules.json
    incident.json

  docs/
    architecture.md
    api.md
    data_model.md
    demo.md

  docker-compose.yml
```

---

# 10. Main domain entities

## Incident

Represents one correction event.

Example fields:

```text
id
name
description
created_at
status

analyte
instrument_id
method_id

affected_start
affected_end

correction_type
correction_definition

source_document
source_reference
```

Example:

```json
{
  "id": "INC-K-001",
  "name": "Potassium calibration bias",
  "analyte": "K",
  "instrument_id": "ANALYZER-7",
  "affected_start": "2026-01-10T00:00:00Z",
  "affected_end": "2026-01-12T00:00:00Z",
  "correction": {
    "type": "relative_interval",
    "subtract_min": 0.2,
    "subtract_max": 0.5
  }
}
```

---

## HistoricalCase

Represents one historical laboratory report.

Fields:

```text
id
incident_id
patient_ref
timestamp

analyte
original_value
unit

instrument_id
method_id

historical_rule_id
historical_output
```

Patient identifiers must be synthetic or pseudonymized.

---

## HistoricalRule

Fields:

```text
id
version
valid_from
valid_to

rule_type
definition
source
```

---

## AnalysisResult

Fields:

```text
id
incident_id
case_id

status
reason

witness
certificate

evaluator
evaluator_version

historical_rule_id
correction_hash

created_at
```

---

# 11. Evidence package

Every result must be explainable.

The backend should produce an evidence object.

Example:

```json
{
  "case_id": "P-002",
  "incident_id": "INC-K-001",

  "original": {
    "potassium": 5.2
  },

  "correction_domain": {
    "potassium": [4.7, 5.0]
  },

  "historical_rule": {
    "type": "threshold",
    "operator": ">",
    "threshold": 5.0
  },

  "historical_output": "HIGH",

  "analysis": {
    "status": "MATERIAL",
    "witness": {
      "potassium": 5.0
    }
  }
}
```

Evidence packages should be exportable as JSON.

---

# 12. Audit requirements

Every analysis must record:

```text
incident ID
case ID
original input
correction definition
historical rule version
evaluator version
timestamp
result
witness/certificate
```

Do not overwrite old analysis results.

If analysis is rerun after a rule or correction change, create another analysis version.

---

# 13. API MVP

Recommended routes.

## Incidents

```text
POST /api/incidents
GET  /api/incidents
GET  /api/incidents/{id}
```

---

## Import

```text
POST /api/incidents/{id}/cases/import
```

CSV upload.

---

## Rules

```text
POST /api/rules
GET  /api/rules
GET  /api/rules/{id}
```

---

## Analysis

```text
POST /api/incidents/{id}/analyze
```

Runs analysis on all affected cases.

Optional:

```text
POST /api/cases/{id}/analyze
```

---

## Results

```text
GET /api/incidents/{id}/results
GET /api/cases/{id}/result
```

Filters:

```text
?status=MATERIAL
?status=IMMATERIAL
```

---

## Evidence

```text
GET /api/results/{id}/evidence
```

---

# 14. Required UI

Version 0.1 needs only four major screens.

## Dashboard

Show:

```text
Total affected
Material
Immaterial
Indeterminate
Non-replayable

Review queue size

Review Compression Ratio
```

Formula:

```text
review_queue =
MATERIAL
+ INDETERMINATE
+ NON_REPLAYABLE
```

and:

```text
RCR =
1 - review_queue / total_affected
```

---

## Incident page

Show:

```text
incident name
description
correction domain
affected period
instrument
method
case count
analysis status
```

---

## Case list

Columns:

```text
Case ID
Original result
Correction domain
Historical rule
Historical output
Materiality status
Reason
```

Filters:

```text
All
Material
Immaterial
Indeterminate
Non-replayable
```

---

## Case detail

Show:

```text
Original result

Correction domain

Historical decision semantics

Historical output

Materiality result

Witness or certificate

Evaluator/version

Audit history
```

This is the most important UI screen for credibility.

---

# 15. Demo incident

Use a synthetic potassium calibration incident.

Scenario:

An analyzer produced potassium values with a positive bias.

Affected period:

```text
48 hours
```

Correction:

```text
true potassium =
reported potassium - [0.2, 0.5] mmol/L
```

Meaning:

```text
reported 5.2
becomes domain
[4.7, 5.0]
```

---

# 16. Demo historical decision rules

Example historical rule:

```text
LOW:
K < 3.5

ROUTINE:
3.5 <= K <= 5.0

HIGH:
K > 5.0

CRITICAL:
K >= 6.0
```

Careful:

HIGH and CRITICAL must have explicit precedence.

Recommended:

```text
CRITICAL if K >= 6.0
HIGH if 5.0 < K < 6.0
ROUTINE if 3.5 <= K <= 5.0
LOW if K < 3.5
```

---

# 17. Required demo cases

## Case A

```text
original = 4.4
correction = [3.9,4.2]
historical output = ROUTINE
```

Expected:

```text
IMMATERIAL
```

All possible corrected values remain ROUTINE.

---

## Case B

```text
original = 5.2
correction = [4.7,5.0]
historical output = HIGH
```

Expected:

```text
MATERIAL
```

Every corrected value is no longer HIGH.

---

## Case C

```text
original = 6.4
correction = [5.9,6.2]
historical output = CRITICAL
```

Expected:

```text
MATERIAL
```

The domain crosses CRITICAL/HIGH.

Witness:

```text
5.9
```

---

## Case D

```text
original = 3.6
correction = [3.1,3.4]
historical rule = missing
```

Expected:

```text
NON_REPLAYABLE
```

---

# 18. Sample synthetic dataset

Create at least 500–1000 synthetic rows.

Fields:

```csv
case_id,timestamp,analyte,original_value,unit,instrument_id,method_id,historical_rule_id,historical_output
```

Example:

```csv
P001,2026-01-10T10:10:00Z,K,4.4,mmol/L,ANALYZER-7,METHOD-K-01,RULE-K-V3,ROUTINE
P002,2026-01-10T10:12:00Z,K,5.2,mmol/L,ANALYZER-7,METHOD-K-01,RULE-K-V3,HIGH
P003,2026-01-10T10:13:00Z,K,6.4,mmol/L,ANALYZER-7,METHOD-K-01,RULE-K-V3,CRITICAL
P004,2026-01-10T10:15:00Z,K,3.6,mmol/L,ANALYZER-7,METHOD-K-01,,ROUTINE
```

---

# 19. Testing requirements

The engine is the critical component.

Tests must exist before UI polish.

## Threshold tests

Test:
- domain entirely below threshold;
- domain entirely above threshold;
- domain crossing threshold;
- exact corrected value;
- inclusive/exclusive threshold boundaries.

---

## Interval tests

Test:
- domain inside same interval;
- domain crossing one boundary;
- domain crossing several classifications;
- correction equal to boundary.

---

## Replayability tests

Missing historical rule:

```text
NON_REPLAYABLE
```

Unknown correction semantics:

```text
INDETERMINATE
```

---

# 20. Safety invariants

These are mandatory.

## Invariant 1

Never emit IMMATERIAL from an unsupported decision type.

Return:

```text
INDETERMINATE
```

---

## Invariant 2

Never silently substitute current rules for missing historical rules.

Return:

```text
NON_REPLAYABLE
```

---

## Invariant 3

Never collapse an interval correction to a midpoint.

Example:

```text
[4.7,5.0]
```

must remain a set/domain.

Do not replace with:

```text
4.85
```

---

## Invariant 4

Never classify timeout, exception or evaluator failure as IMMATERIAL.

---

## Invariant 5

All MATERIAL results should include a witness where technically possible.

---

## Invariant 6

All IMMATERIAL results should include a human-readable certificate/explanation.

---

# 21. Security scope for MVP

For demo:

Use synthetic data only.

Design so that later production can support:

```text
pseudonymization
RBAC
encrypted storage
audit logs
GDPR-compatible workflows
```

Do not implement full healthcare security certification in v0.1.

Do not claim HIPAA/GDPR/ISO compliance simply because technical controls exist.

---

# 22. What NOT to build yet

Do NOT implement:

```text
HL7 interface engine
FHIR server
EHR integration
real patient data
real-time clinical alerts
ML prediction
LLMs in materiality engine
multi-tenant SaaS
complex RBAC
Kubernetes
microservices
SMT solver
MILP solver
distributed solver racing
graph decomposition
adaptive query planning
billing
SSO
```

These may come later.

For MVP:

```text
CSV/JSON
FastAPI
SQLite
React/Next.js
deterministic rule engine
Docker
```

is enough.

---

# 23. Implementation phases

## Phase 1 — Domain engine

Build first:

```text
CorrectionDomain
DecisionRule
MaterialityEvaluator
MaterialityResult
```

No frontend.

All demo test cases must pass.

---

## Phase 2 — Incident analysis

Implement:

```text
Incident
HistoricalCase
HistoricalRule
AnalysisResult
```

and bulk analysis.

---

## Phase 3 — persistence + API

Implement database and FastAPI routes.

---

## Phase 4 — synthetic incident

Generate 500–1000 potassium cases.

Run full incident.

Expected output should include all four statuses.

---

## Phase 5 — frontend

Build:

```text
Dashboard
Incident page
Case list
Case detail
```

---

## Phase 6 — evidence and export

Support:

```text
JSON evidence package
CSV result export
analysis audit history
```

---

# 24. Definition of Done for MVP v0.1

The MVP is complete when a developer can:

1. clone repository;
2. run:

```bash
docker compose up
```

3. open the frontend;
4. import the demo potassium incident;
5. analyze 500+ historical cases;
6. view materiality classifications;
7. filter by status;
8. open a case;
9. see original value, correction domain, historical rule and explanation;
10. export analysis results.

And all engine tests pass.

---

# 25. Product metrics to show in demo

Dashboard:

```text
Affected cases
Material
Immaterial
Indeterminate
Non-replayable
Review queue
Review Compression Ratio
```

Never call IMMATERIAL:

```text
safe patient
```

or:

```text
no clinical impact
```

Use:

```text
Invariant under modeled correction and historical rule
```

because the system only proves invariance within its explicit modeled semantics.

---

# 26. Architecture principles

Prefer:

```text
boring technology
explicit domain models
deterministic logic
small modules
strong tests
clear auditability
```

Avoid:

```text
AI-first architecture
premature abstractions
distributed services
generic workflow engines
dynamic DSLs
clever metaprogramming
```

The engine should be easy to inspect.

---

# 27. Long-term architecture context

Future versions may support:

```text
HL7 v2
FHIR
LOINC
multiple analytes
correlated corrections
categorical corrections
cross-record correction constraints
LP/MILP/SMT verification
historical model replay
signed correction assertions
cross-organization correction feeds
query planning
formal proof certificates
```

But none of this is required for v0.1.

---

# 28. Business context

The initial target market is:

```text
diagnostic laboratories / health-system laboratories
```

The first commercial hypothesis:

> When a laboratory correction affects many historical reports, the system can reduce the number of cases requiring expert review while preserving auditable evidence.

Pilot target:

```text
100–500 already corrected
and already human-adjudicated cases
```

Pilot success criteria:

```text
0 known false-clears

Review Compression Ratio >= 50%

historical semantic/replayability coverage >= 75%
```

This product is NOT intended to replace medical judgment.

It is intended to reduce the review population.

---

# 29. Critical conceptual distinction

The most important concept in the system:

```text
Affected != Materially affected
```

Lineage answers:

```text
Which historical cases depended on corrected information?
```

The engine answers:

```text
For which of those cases could the correction have changed the modeled historical decision?
```

That second question is the core product capability.

---

# 30. Instructions to Claude Code

Before writing code:

1. Read this full document.
2. Produce a short implementation plan.
3. Create the repository structure.
4. Implement the domain engine before frontend.
5. Add tests for every evaluator.
6. Implement the potassium incident end-to-end.
7. Do not add functionality outside MVP scope without a concrete dependency.
8. Preserve every safety invariant in this document.
9. Prefer simple explicit code over framework-heavy abstractions.
10. Keep the application runnable after each implementation phase.

The first milestone is not a polished UI.

The first milestone is:

```text
python test suite
+
500-row potassium incident
+
correct MATERIAL / IMMATERIAL /
INDETERMINATE / NON_REPLAYABLE results
```

Only after that should the frontend be built.
