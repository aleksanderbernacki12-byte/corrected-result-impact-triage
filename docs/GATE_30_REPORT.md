# Gate 30: MVP Validation & Red Team

Date: 2026-09-20
Scope: `corrected-result-impact-triage/` at commit `e652090` (all six MVP phases + Docker Compose complete)
Primary objective: try to produce an incorrect `IMMATERIAL` result.

## Result: three genuine false-`IMMATERIAL` paths found and fixed. Zero remain known. All six kill criteria pass. One severe (but non-kill-criterion) scale defect found and left unfixed by design.

---

## 1. Critical findings

| # | Severity | Finding | Status |
|---|----------|---------|--------|
| 1 | **BLOCKER** | NaN / non-finite `original_value` or corrected domain produces a false `IMMATERIAL` | **FIXED** |
| 2 | **BLOCKER** | No unit-mismatch protection anywhere in the engine | **FIXED** |
| 3 | **BLOCKER** | Evidence package can't reproduce a result (missing rule version, evaluator version, timestamp) | **FIXED** |
| 4 | **HIGH** | `HistoricalRule.valid_from`/`valid_to` stored but never checked against `case.timestamp` | **FIXED** |
| 5 | **HIGH** | Dashboard totals silently diverge from Case List totals after any re-analysis | **FIXED** |
| 6 | **HIGH** | Case List page has no pagination; collapses at real-world incident scale | **NOT FIXED** (reported only — see §1.6) |
| 7 | **MEDIUM** | `HistoricalCase.id` is a global primary key; cross-incident id collisions raise a raw unhandled 500 | **NOT FIXED** (reported only) |

### 1.1 BLOCKER — NaN / non-finite domain → false `IMMATERIAL`

**Where:** `app/engine/threshold.py`, `app/engine/interval.py`

Both evaluators computed `lo, hi = correction.resolve_domain(original_input)` and then compared `rule.label_for(lo)`, `rule.label_for(hi)`, `rule.label_for(original_input)` with no check that any of these three numbers were finite. For `IntervalBand.contains()`, every comparison against `NaN` (`x < min`, `x == min`, `x > max`, `x == max`) evaluates to `False` in Python, so the containment check silently falls through to `True` for the **first** band in the list. For `ThresholdRule.label_for()`, every comparison operator returns `False` for `NaN`, so it silently resolves to `false_label`. Critically, **both the original label and the corrected-domain labels are computed the same wrong way**, so they trivially agree with each other and the evaluator concludes `IMMATERIAL`.

**Realistic attack path (not contrived):** a single blank cell in an imported CSV's `original_value` column. `pandas.read_csv(..., dtype=str)` still returns `NaN` (a float) for an empty cell even under `dtype=str`; `import_service.py`'s `clean()` helper only nulls out the *optional* fields (`patient_ref`, `method_id`, `historical_rule_id`) — `original_value` goes straight to `float(row["original_value"])`, and `float(nan) == nan` raises nothing. Pydantic's `float` field accepts `NaN` without complaint. The case is persisted successfully and analyzed successfully — as `IMMATERIAL`.

Reproduced end-to-end in `tests/test_gate30_adversarial.py::TestNonFiniteDomainsFailClosed::test_blank_original_value_cell_in_csv_import_does_not_reach_immaterial_end_to_end`, confirmed to fail against the pre-fix code (`assert result.status != MaterialityStatus.IMMATERIAL` failed; the pipeline returned `IMMATERIAL`, reason `"All admissible corrected values in [nan, nan] remain classified as 'LOW'"`).

**Fix:** `app/engine/_validation.py` (new) — `all_finite(*values)`. Called at the top of both `evaluate_threshold` (`threshold.py:28`) and `evaluate_interval` (`interval.py:28`), immediately after resolving the domain, before any label comparison. A non-finite `original_input`, `lo`, or `hi` now returns `INDETERMINATE` with an explicit reason, never reaching the label-comparison logic. This also transitively closes the same hole for `ExactCorrection(corrected_value=NaN)` and `IntervalCorrection(low=NaN, high=NaN)` posted directly via the API — `IntervalCorrection`'s own `low > high` validator does **not** reject `NaN` bounds (`nan > nan` is `False` in Python, so the check silently passes), so the evaluator-level guard is the only thing standing between a malformed API payload and a false verdict.

### 1.2 BLOCKER — no unit-mismatch protection

**Where:** engine-wide. `HistoricalCase.unit` is captured on import and persisted, but was never read by `evaluate_threshold`, `evaluate_interval`, `evaluate_materiality`, or `analyze_case`. `ThresholdRule`/`IntervalRule` had no unit of their own to compare against. A case reported in the wrong unit (e.g. a value that's actually mg/dL fed into a rule whose bands were calibrated for mmol/L) is compared as a bare number with zero indication anything is wrong — a routine mg/dL creatinine-scale number could easily land inside a mmol/L potassium ROUTINE band and get silently, confidently classified.

**Fix:** added an optional `unit: str | None = None` field to `HistoricalRule` (`app/domain/models.py:58`, threaded through the ORM in `app/db/models.py` and `incident_service.py`). `analysis_service._unit_mismatch_reason()` (`analysis_service.py:40`) compares `case.unit` against `rule.unit` (case/whitespace-normalized) and, on a genuine mismatch, routes the case to `NON_REPLAYABLE` before it ever reaches an evaluator — **never** attempts any unit conversion (that would be a new feature, out of scope for this gate; this only refuses to silently compare). `unit=None` (the default, for backward compatibility with rules that predate this field) skips the check rather than refusing everything.

### 1.3 BLOCKER — evidence package insufficient to reproduce a result

**Where:** `app/services/evidence_service.py`, `app/domain/models.py::EvidencePackage`

The evidence package's `historical_rule` field dumped only `rule.definition` (e.g. `{"type": "interval", "bands": [...]}`)  — it carried **no rule id, no rule version, no valid_from/valid_to**. The `analysis` dict carried `status`/`reason`/`witness`/`certificate` but not `evaluator`/`evaluator_version`. There was no analysis timestamp anywhere in the package. Per Gate 30 §6's own checklist (original input, correction domain, historical rule, **historical rule version**, historical output, **evaluator**, **evaluator version**, witness/certificate, **analysis timestamp**), three of eight required elements were missing. Without the rule version and evaluator version, a result produced today cannot be distinguished from one that would be produced by a *future*, changed rule or evaluator — the whole point of an audit trail.

**Fix:** `historical_rule` now nests `id`, `version`, `valid_from`, `valid_to`, `unit`, `source`, and `definition`. `analysis` now includes `evaluator`/`evaluator_version`. A new top-level `analysis_timestamp` field (`app/domain/models.py:85`) is populated from `AnalysisResult.created_at`. `build_evidence_package()`'s signature was tightened from `MaterialityResult` to `AnalysisResult` (the only type it's ever actually called with — `api/analysis.py::get_evidence`) since `created_at` only exists there. Frontend `EvidencePanel.tsx` now renders these three new fields explicitly.

### 1.4 HIGH — rule validity window never enforced

**Where:** `app/services/analysis_service.py`

`HistoricalRule.valid_from`/`valid_to` exist specifically to answer "was this rule actually in effect when this case occurred", but nothing ever checked `case.timestamp` against them. A case whose `historical_rule_id` points at a real, resolvable rule — just the *wrong version* for its own timestamp — was accepted and evaluated as if the replay were faithful.

**Fix:** `_outside_validity_window_reason()` (`analysis_service.py:51`) checks `rule.valid_from <= case.timestamp < rule.valid_to` and returns `NON_REPLAYABLE` on violation, run before evaluation alongside the unit check. Verified against synthetic incident D (§3 below): cases deliberately tagged with the wrong side of a mid-incident rule-version change are correctly rejected as `NON_REPLAYABLE`, while correctly-tagged cases evaluate normally.

### 1.5 HIGH — Dashboard totals diverge from Case List totals after re-analysis

**Where:** `frontend/app/dashboard/page.tsx`, `frontend/lib/metrics.ts`

`run_incident_analysis` is (correctly) append-only — every re-run of analysis adds a fresh `AnalysisResult` row per case rather than overwriting the previous one (audit history). `GET /api/incidents/{id}/results` therefore returns **every** historical run, not just the latest. The Case List page already deduplicated this to latest-result-per-case locally; `computeIncidentMetrics()` (used by the Dashboard) did not — it counted every row in the raw list, so `Total affected` (and every other metric) silently inflated by exactly the case count on every re-run, while the Case List page kept showing the correct number. This is precisely the kill-criterion-4 shape of bug (aggregate view disagreeing with the persisted/per-case truth) triggered by the app's own "Run analysis" button.

**Fix:** the local `latestResultByCaseId()` helper was promoted out of `cases/page.tsx` into `lib/metrics.ts` and is now called *inside* `computeIncidentMetrics()` itself, so every current and future caller gets the dedup for free instead of having to remember to apply it.

**Live-verified**, not just unit-tested: seeded the canonical 600-case potassium demo, ran `/analyze` twice (600 → 1200 persisted `AnalysisResult` rows, confirmed via `GET /results`), then loaded `/dashboard?incident=INC-K-001` in a real browser both before and after the second run. `Total affected` read `600` both times; the Case List page's `"600 cases"` heading matched throughout.

### 1.6 HIGH, not fixed — Case List page does not scale (reported, not remediated this gate)

**Where:** `frontend/app/incidents/[incidentId]/cases/page.tsx`, `frontend/components/CaseTable.tsx`

The Case List page has no pagination, filtering-on-the-server, or virtualization — it renders one `<table>` row per case, unconditionally, for the entire incident. Measured against a real running backend + `next dev` frontend (not a synthetic benchmark):

| Cases | Page load time | Response size |
|---|---|---|
| 600 (documented MVP demo scale) | sub-second | small |
| 5,000 | **~12 seconds** (both cold and warm) | **19.4 MB** of HTML |
| 50,000 | **did not complete in 10+ minutes**; had to be force-killed | — |

Worse: while the 50,000-row request was in flight, the Next.js server stopped responding to **unrelated** requests entirely — a `browser_navigate` to a completely different incident's `/dashboard` page (a fast, ~30 KB response under normal conditions) also timed out. Node's single-threaded event loop appears to be monopolized by synchronously building an enormous React tree, so one oversized incident can make the whole app unresponsive for every other incident and every other user, not just degrade its own page.

**Why this is reported but not fixed:** PROJECT_CONTEXT.md section 15 documents the MVP's own target scale as "500-1000 HistoricalCase rows," and the app performs well within that range (confirmed live at 600 cases). A real fix is pagination (or virtualization) — a genuine new feature (page-size UI, URL page param, and ideally a backend `LIMIT`/`OFFSET` query), not a defect against the existing specification, so per this gate's explicit instruction not to add product features, it is left as a flagged limitation rather than implemented here. **This is the single most important caveat on this report's final verdict** — see §8.

### 1.7 MEDIUM, not fixed — global case-id collisions raise an unhandled 500

**Where:** `app/services/import_service.py`, `app/db/models.py::HistoricalCaseORM`

`HistoricalCaseORM.id` is a single global primary key, not scoped per incident. Discovered by accident while writing the scale test (§5): reusing the same sequential id scheme (`P0001`, `P0002`, …) across two different incidents' imports raised a raw, unhandled `sqlalchemy.exc.IntegrityError` (surfaced as a generic 500) instead of a clean validation error identifying the colliding case id. Not a materiality-correctness issue and not a kill criterion, but worth fixing in a future pass — either scope the primary key to `(incident_id, case_id)` or return a clean 409/422 from the import endpoint.

---

## 2. False-`IMMATERIAL` findings — every discovered path

Only one root cause produces a false `IMMATERIAL`, reachable two ways:

1. **`original_value` is `NaN`** (realistic: a blank cell in an imported CSV) combined with a correction whose resolved domain is *also* computed from `original_value` (`RelativeIntervalCorrection`) → both domain endpoints and the "original" label are derived from the same `NaN`, so they trivially agree → false `IMMATERIAL`.
2. **The correction's resolved domain is `NaN` on its own** (e.g. `ExactCorrection(corrected_value=NaN)`, or `IntervalCorrection(low=NaN, high=NaN)` — which is *not* rejected at construction, since `NaN > NaN` is `False`) even with a perfectly normal `original_value` → both domain endpoints resolve to the same (bogus, first-band-or-`false_label`) classification independent of what the true label should be → false `IMMATERIAL` whenever that bogus classification happens to coincide with the real original label.

Both are closed by the same fix (§1.1). No other false-`IMMATERIAL` path was found across: threshold boundary matrix (6 cases), interval boundary matrix (5 cases), missing/unresolvable rule references, `ConjunctionRule`/`CategoricalCorrection` unsupported combinations, empty categorical domains, unit mismatches, rule-version windows, or 1,000 total hypothesis-generated randomized rule/correction/input combinations checked against an independent brute-force oracle (§4).

---

## 3. Additional synthetic incidents (section 3)

Six new incidents, 120 cases each (>=100 required), generated by `backend/scripts/generate_gate30_incidents.py`, written to `sample_data/gate30/<incident_id>/`, each run through the real `analyze_case()` pipeline and asserted in `tests/test_gate30_synthetic_incidents.py`:

| ID | Scenario | Verified property |
|---|---|---|
| A | Positive calibration bias (`RelativeIntervalCorrection`, subtract > 0) | Genuine MATERIAL/IMMATERIAL mix, zero NON_REPLAYABLE/INDETERMINATE |
| B | Negative calibration bias (subtract < 0, so the domain moves *above* the reported value) | Same, plus explicit check that the resolved domain is above `original_value` |
| C | Exact-value correction (mislabeled calibrator batch, all cases correct to one certified value) | Genuine mix; every MATERIAL witness is exactly the certified value |
| D | Reference interval changed mid-incident (two rule versions, `valid_to`/`valid_from` split at the incident midpoint, plus a handful of cases *deliberately* tagged with the wrong version for their timestamp) | Correctly-tagged cases evaluate normally; deliberately mislabeled cases are `NON_REPLAYABLE`, never silently evaluated under the wrong version; zero false `IMMATERIAL` anywhere in the incident |
| E | Historical rule records lost (5/6 of cases have no `historical_rule_id`, 1/6 reference a nonexistent id; a real, unrelated rule exists in the registry but is referenced by no case) | Every case is `NON_REPLAYABLE`; explicitly confirmed the unreferenced rule is never substituted in |
| F | Unsupported correction semantics (`CategoricalCorrection` against an `IntervalRule`) | Every case is `INDETERMINATE`, never `IMMATERIAL` |

All 12 assertions pass.

---

## 4. Ground-truth oracle / property-based testing (section 4)

`tests/test_gate30_oracle.py` implements an independent brute-force reference evaluator (`oracle_materiality()`) that does **not** reuse any production code path. Instead of the production shortcut of checking only the two domain endpoints (which is sound *because* `IntervalRule` bands are validated at construction to be contiguous/non-overlapping, i.e. the label is monotonic in `x`), the oracle densely samples 2,000 points across the full resolved domain and majority-votes whether any sampled point disagrees with the original label.

Using `hypothesis` (added as a new dev/test dependency, pinned in `requirements.txt`), both `evaluate_threshold` and `evaluate_interval` were checked against the oracle over **500 randomly generated examples each** (random operator/threshold or random contiguous band layouts, random correction type and parameters, random finite `original_input`) — **1,000 total randomized comparisons, each against a 2,000-point dense sample, zero disagreements.**

```
tests/test_gate30_oracle.py::test_threshold_evaluator_matches_brute_force_oracle PASSED
tests/test_gate30_oracle.py::test_interval_evaluator_matches_brute_force_oracle PASSED
```

This independently validates the monotonicity assumption documented in `interval.py`'s own comment, rather than just trusting it.

---

## 5. Scale test (section 5)

Run via `backend/scripts/gate30_scale_test.py` — real FastAPI `TestClient` (real ASGI request/response cycle) over a real on-disk SQLite file (not `:memory:`), three incidents sharing one growing database file:

| Scale | Import (write) | Analyze | cases/sec | Read all results | CSV export | Cumulative DB size |
|---:|---:|---:|---:|---:|---:|---:|
| 500 | 0.061 s | 0.061 s | 8,160 | 0.006 s | 0.007 s | 0.40 MB |
| 5,000 | 0.553 s | 0.253 s | 19,780 | 0.048 s | 0.079 s | 3.73 MB |
| 50,000 | 6.020 s | 2.740 s | 18,251 | 0.557 s | 0.827 s | 38.26 MB |

**Backend API + database: no bottleneck at any tested scale.** Import, analysis, bulk read, and CSV export all stay comfortably sub-10-seconds even at 50,000 cases, and cases/sec is roughly stable (~18-20k/s) rather than degrading — SQLite handles this MVP's write/read volumes without strain.

**Frontend loading behavior is the opposite story** — see §1.6. This is the one place where "don't optimize prematurely unless a clear bottleneck appears" was directly tested against a bottleneck that did, unambiguously, appear.

---

## 6. Auditability test (section 6): **PASS**

`backend/scripts/gate30_auditability_check.py` seeded all six new Gate 30 incidents into a running backend (alongside the pre-existing scale-test incidents, for a varied sample across all four statuses), then randomly sampled 20 of the 55,720 persisted results and, for each:

1. Fetched the full evidence package via the real `GET /api/results/{id}/evidence` endpoint.
2. Verified every required field was present: original input, historical output, evaluator + evaluator version, analysis timestamp, and — for any `MATERIAL`/`IMMATERIAL` verdict specifically — the historical rule (with id/version).
3. For every sampled `MATERIAL`/`IMMATERIAL` result, **independently reproduced the classification from scratch** using a from-the-evidence-package-only reimplementation (no import of `app.engine.*`, deliberately — see `reproduce_interval_or_threshold()`), and compared it against the evidence package's own recorded status.

```
Sample size: 20
Independently reproduced MATERIAL/IMMATERIAL verdicts: 18
Failures: 0
PASS: every sampled evidence package was complete and self-reproducing.
```

(The other 2 of the 20 were `NON_REPLAYABLE`/`INDETERMINATE`, which have no domain to reproduce — their field-completeness still passed.) No hidden application state was needed at any point — everything came from the evidence package's own JSON.

---

## 7. UI integrity test (section 7): **PASS**

- **Status badge mapping** (`frontend/components/StatusBadge.tsx`): a `Record<MaterialityStatus, string>` keyed by the same exhaustive union TypeScript uses everywhere else in the codebase — there is no default/fallback case for it to fall into, so `tsc` itself would reject an unhandled status. Live screenshots confirm MATERIAL renders solid red, IMMATERIAL solid emerald, NON_REPLAYABLE solid slate — visually unambiguous, never confusable with each other.
- **Review Compression Ratio / review queue**: `lib/metrics.ts` computes `reviewQueue = MATERIAL + INDETERMINATE + NON_REPLAYABLE`, exactly PROJECT_CONTEXT.md's formula.
- **Dashboard totals vs. Case List totals**: fixed in §1.5 and live-verified to agree (600 = 600) both before and after a re-analysis that doubled the underlying persisted row count.
- **Filters don't change aggregate truth**: the Case List's status filter is a server-side query-string filter (`?status=X`) that narrows which rows render; it doesn't touch `computeIncidentMetrics()` or the Dashboard, which always operates on the full, deduplicated result set regardless of any filter state elsewhere in the UI.

---

## 8. Test counts

| Category | Count |
|---|---|
| Backend unit/integration tests (pytest, all passing) | **163** (114 pre-existing from Phases 1-6 + 34 new adversarial + 1 new evidence-completeness + 12 new synthetic-incident + 2 new oracle property tests) |
| — of which: new Gate 30 adversarial tests (`test_gate30_adversarial.py`) | 34 |
| — of which: new Gate 30 oracle/property tests (`test_gate30_oracle.py`) | 2 (each running 500 Hypothesis examples) |
| — of which: new Gate 30 synthetic-incident tests (`test_gate30_synthetic_incidents.py`) | 12 |
| — of which: new/updated evidence-package auditability tests (`test_evidence_service.py`) | 12 (1 new, 11 pre-existing updated for the new `AnalysisResult`-typed fixture) |
| Randomized property-based comparisons against the independent oracle | 1,000 (500 threshold + 500 interval), each checked against a 2,000-point dense sample |
| New synthetic incidents built and exercised end-to-end | 6 (A-F), 120 cases each = 720 cases |
| Auditability spot-check sample | 20 results (out of 55,720 persisted during this gate) |
| Scale-test case volumes exercised | 500 / 5,000 / 50,000 |
| **Failures remaining** | **0** (all RED tests written during this gate went GREEN after their corresponding fix; no known failing test exists in the suite) |

---

## 9. Final verdict

### `READY_FOR_EXTERNAL_DEMO`

**Rationale**, checked directly against the six kill criteria:

1. ~~Any known false `IMMATERIAL`~~ — **none remain.** The two root causes found (§2) are both fixed, verified by targeted regression tests, 1,000 randomized oracle comparisons, and 720 synthetic-incident cases across six new scenarios, with zero remaining failures.
2. ~~Missing historical rule silently falls back to current rule~~ — **does not happen.** Confirmed by test and by synthetic incident E (a real, unrelated rule sits in the registry and is never substituted in for 120 rule-less cases).
3. ~~Unsupported semantics can produce `IMMATERIAL`~~ — **does not happen.** Confirmed by test and by synthetic incident F (`INDETERMINATE` for all 120 cases).
4. ~~Dashboard totals disagree with persisted results~~ — **fixed and live-verified** (§1.5).
5. ~~Evidence package cannot reproduce an `IMMATERIAL` classification~~ — **fixed and live-verified**, 20/20 auditability sample, independent reproduction from evidence-package fields alone (§6).
6. ~~Analysis history overwritten instead of versioned~~ — **does not happen**, confirmed both by pre-existing test and live (600→1200 rows after two runs, both fully retained).

**The one caveat that should travel with this verdict:** stay within the MVP's own documented demo scale (PROJECT_CONTEXT.md section 15's "500-1000 cases" — the canonical 600-case potassium incident performs correctly and quickly). Do **not** import or demo an incident materially larger than that without first addressing §1.6 — at 5,000 cases the Case List page already takes ~12 seconds and 19 MB to load, and at 50,000 cases it did not finish in 10+ minutes and stalled the entire frontend server for every other page and every other incident. This is a real, measured limitation, not a correctness defect, and was deliberately left unfixed per this gate's "no new product features" boundary (pagination) — but it should be the very next thing addressed before this app is exposed to a larger, less controlled dataset than its own demo.
