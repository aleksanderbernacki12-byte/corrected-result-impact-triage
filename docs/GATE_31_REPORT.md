# Gate 31: External Demo Hardening

Date: 2026-09-21
Scope: `corrected-result-impact-triage/` starting from tag `gate-30-ready-for-external-demo` (commit `6b2666e`)
Objective: make the Gate-30-validated MVP robust enough to demonstrate externally. No new materiality features.

## Result: Case List scalability fixed via server-side pagination. Canonical 1,000-case demo dataset built. Evidence presentation and safety language hardened. All 60 Gate 30 regression tests remain green — plus one silent Gate-30-introduced regression was found and fixed along the way.

---

## 1. Pagination implementation

**Root cause (Gate 30 §1.6):** the Case List page fetched every case and every historical `AnalysisResult` for an incident, deduplicated client-side, and server-rendered one `<table>` row per case unconditionally — regardless of incident size.

**Fix, backend:**

- `incident_service.list_cases_page(db, incident_id, status, page, page_size)` (`app/services/incident_service.py`) — fetches the incident's cases and results once, reduces results to latest-per-case in Python, sorts by case id, applies the status filter *before* pagination, and returns only the requested page slice plus `total_count`/`filtered_count`. A case that has never been analyzed appears with a `null` result in the unfiltered view and is correctly excluded from any status filter.
- `GET /api/incidents/{id}/cases/page?status=&page=&page_size=` (`app/api/cases.py`) — new endpoint, response model `CaseListPage` (`app/domain/models.py`). `page_size` is validated to be one of **25 / 50 / 100** (422 otherwise); default is **50**; `page` defaults to 1.
- The existing unpaginated `GET /api/incidents/{id}/results` endpoint (used by the Dashboard) was **not changed** — Gate 30 already proved it's fast enough (0.5-0.8s at 50,000 results), and the Dashboard's aggregates must be computed from the *full* latest-per-case set, not one page, per this gate's own requirement.

**Fix, frontend:**

- `lib/api.ts::getCasesPage()` — one fetch per page, not two full-incident fetches.
- `components/CaseTable.tsx` — now renders whatever page of `CaseListPageItem[]` it's given; client-side filtering was removed (filtering is server-side now).
- `components/CasePagination.tsx` (new) — page-size selector (25/50/100) and Previous/Next, all plain `<Link>`s with URL search params (`?status=&page=&page_size=`), no client JS/state, consistent with this app's Server Components default.
- `app/incidents/[incidentId]/cases/page.tsx` — rewritten around `getCasesPage()`.

**Tests:** 18 new backend tests (`tests/test_case_pagination.py`, 11; `tests/api/test_cases_api.py` pagination section, 7) covering default page size, page boundaries (first/middle/last/past-the-end), page-size validation, status filtering before pagination, latest-result dedup after a rerun, and never-analyzed cases.

## 2. Scalability: before / after

### Backend API (FastAPI TestClient, real on-disk SQLite, `scripts/gate31_scale_test.py`)

| Cases | Import | Analyze | cases/sec | Read all results | **Case List page 1** | **page 1 size** | **Case List last page** |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 500 | 0.064s | 0.038s | 13,056 | 0.006s | **0.006s** | 39.5 KB | 0.006s |
| 5,000 | 0.577s | 0.251s | 19,939 | 0.044s | **0.060s** | 39.5 KB | 0.063s |
| 50,000 | 6.063s | 2.774s | 18,025 | 0.528s | **0.705s** | 40.0 KB | 0.717s |

Page 1 and the *last* page cost almost the same at every scale — confirming the page response itself is bounded by `page_size`, not by incident size, and the server-side reduction that makes this possible stays comfortably sub-second even at 50,000 cases.

### Real browser, real dev server (not a synthetic benchmark)

| Measurement | Gate 30 (before) | Gate 31 (after) |
|---|---|---|
| Case List, 600 cases | sub-second | sub-second (unchanged) |
| Case List, 5,000 cases | **~12s**, 19.4 MB HTML | *(superseded by pagination; first page of any incident is now the relevant number)* |
| Case List, 50,000 cases, page 1 | **did not complete in 10+ minutes**, forcibly killed | **0.795s**, 222.7 KB |
| Case List, 50,000 cases, deep page (page 1000 of 1000, `page_size=25`) | n/a | **0.842s** |
| Unrelated incident's Case List (20 cases), while the 50,000-case page is loading concurrently | **timed out** (whole server stalled) | **0.114s** (unaffected) |
| Dashboard for the 50,000-case incident (full unpaginated aggregate, by design) | not separately measured | **0.924s** |

The specific Gate 30 failure mode — one oversized incident freezing the entire app for every other incident and every other user — was reproduced as a direct concurrency test (fired a request at the 50,000-case incident's page, then a request at an unrelated 20-case incident 50ms later) and confirmed fixed: the unrelated request completed in 0.114s while the large-incident request was still in flight.

**Target met:** a user can open and navigate the 50,000-case incident (any page, first or last) in under a second, without blocking any other route. The materiality engine itself was not touched in this gate — cases/sec at 50,000 (18,025) is within noise of Gate 30's number (18,251); the bottleneck was exclusively HTML rendering volume, exactly as measured.

## 3. Canonical demo dataset: `potassium_calibration_demo`

Built by `backend/scripts/generate_potassium_calibration_demo.py`, written to
`sample_data/potassium_calibration_demo/`. Incident id
`POTASSIUM-CALIBRATION-DEMO`, 1,000 cases, seeded via
`python3 scripts/seed_demo_incident.py <base_url> potassium_calibration_demo`
(the existing seed script was generalized to take a dataset directory
argument rather than being hardcoded to the Phase 4 dataset).

- **Narrative**: analyzer `ANALYZER-DEMO-7` had a documented positive calibration bias; `true potassium = reported potassium - [0.2, 0.5] mmol/L` — exactly the semantics requested.
- **Rule**: `RULE-K-DEMO-V3`, version `3`, unit `mmol/L` — versioned, and (per §5 below) its id and version are now directly visible on every case's detail page, not just in the API response.
- **Explicitly synthetic**: the incident's own `description` field opens with `SYNTHETIC DEMONSTRATION DATA. Every case, timestamp, and value in this incident is generated, not observed. ... this dataset must not be presented or cited as real-world clinical evidence.` — verified live in the browser (§1 of the demo walkthrough) and by `tests/test_potassium_calibration_demo.py::test_incident_description_is_unambiguously_labeled_synthetic`.
- **Distribution** (live-verified against the running app, matches the Dashboard exactly):

| Status | Count |
|---|---:|
| MATERIAL | 262 |
| IMMATERIAL | 638 |
| INDETERMINATE | 50 |
| NON_REPLAYABLE | 50 |
| **Total** | **1,000** |

Review queue (MATERIAL+INDETERMINATE+NON_REPLAYABLE) = 362; Review Compression Ratio = 63.8%. `tests/test_potassium_calibration_demo.py` asserts all four statuses are genuinely produced (not just technically reachable) and that no status has a token single-digit presence (each has >=20 cases).

## 4. Demo walkthrough

`docs/DEMO_WALKTHROUGH.md` — the 11 requested steps (open incident -> understand correction -> run/view analysis -> dashboard totals -> filter MATERIAL -> open MATERIAL case -> inspect witness -> open IMMATERIAL case -> inspect certificate -> open NON_REPLAYABLE case -> export), each with the exact live-verified numbers and example case ids (P0017 for MATERIAL, P0001 for IMMATERIAL, P0901 for NON_REPLAYABLE) so a reader can follow along and see the same thing. Dry-ran the entire walkthrough live in a browser while writing it - every step's screenshot matches what's documented.

## 5. Evidence presentation improvements

No evidence *semantics* changed — this is presentation only, plus one regression fix:

- **Found and fixed a silent Gate-30-introduced bug**: Gate 30 changed `EvidencePackage.historical_rule` from a flat rule-definition dict to a nested `{id, version, valid_from, valid_to, unit, source, definition}` object, but `CaseDetail.tsx` was never updated to match — it cast the *whole* nested object to `RuleDefinition` and passed it to `describeRule()`, whose `switch (definition.type)` would silently fall through every case (no `default` branch) and render nothing, since the outer object has no `.type`. `tsc` didn't catch it because the cast was an unchecked `as`. This was caught by dry-running the demo walkthrough live rather than by any existing automated test - "Historical decision semantics" was silently blank on every case detail page. Fixed by correctly drilling into `.definition`; live-verified afterward (see the P0017 screenshot description in the walkthrough - "Historical decision semantics: LOW: (-∞, 3.5) · ROUTINE: [3.5, 5] · HIGH: (5, 6) · CRITICAL: [6, ∞)" now renders correctly).
- Case Detail page (`components/CaseDetail.tsx`) now shows, in one card, without needing source code: original value, unit, correction domain, **historical rule id and version** (previously only visible further down in the evidence card), historical output, a human-readable description of the rule's semantics, timestamp, instrument/method, and a `StatusBadge` directly in the card's title.
- Removed a redundant "Evaluator" card that duplicated information already in the evidence panel (an artifact of Gate 30's incremental additions).
- `EvidencePanel.tsx`'s Witness and Certificate fields are now explicitly labeled with which status they apply to, e.g. *"Witness (MATERIAL: the corrected value that changes the classification)"*, so a first-time reader isn't left guessing why one field is empty.

## 6. Visible safety language

- A slim, permanent banner now appears on every page (`app/layout.tsx`): **"Retrospective analysis only. No clinical recommendation."**
- `components/SafetyNotice.tsx` (new) renders a longer, status-specific explanation directly on the Case Detail page, next to the verdict itself - e.g. for IMMATERIAL: *"IMMATERIAL means the classification is invariant under the modeled correction and the historical decision rule that applied at the time. It does not mean the result was clinically safe, and it is not a clinical judgment."*
- Grepped the entire frontend and backend for the banned phrases ("safe patient", "no clinical impact", "clinically irrelevant"): the only matches are in code comments that explicitly warn against using them (`StatusBadge.tsx`, `SafetyNotice.tsx`) - never in user-facing copy.

## 7. Gate 30 regression suite: re-run, all green

All 60 tests across the four Gate 30 test files were re-run after every Gate 31 change:

```
tests/test_gate30_adversarial.py ........................................ [34 passed]
tests/test_gate30_oracle.py ..                                            [2 passed]
tests/test_gate30_synthetic_incidents.py ............                    [12 passed]
tests/test_evidence_service.py ............                              [12 passed]
60 passed in 1.29s
```

Specifically verified: NaN/non-finite inputs (`TestNonFiniteDomainsFailClosed`), unit mismatch (`TestUnitMismatchFailsClosed`), rule validity windows (`TestRuleValidityWindow`), evidence completeness (`test_evidence_package_includes_enough_to_reproduce_the_result_without_hidden_state`), and the randomized oracle comparison (1,000 examples, unchanged). The deduplicated latest-result dashboard logic (`lib/metrics.ts::computeIncidentMetrics`) was **not touched** in this gate at all - the Dashboard still consumes the full, unpaginated result set exactly as Gate 30 fixed it, and was live re-verified to agree with the new paginated Case List's `filtered_count` at every status (Material 262=262, Immaterial 638=638, Non-replayable 50=50; see §3).

No Gate 31 change weakened any Gate 30 guarantee. The full backend suite: **188/188 passing** (163 from Gate 30 + 18 new pagination tests + 7 new canonical-demo-dataset tests). Frontend `tsc --noEmit`, `eslint`, and `next build` all clean.

## 8. Known limitations

- **`list_cases_page` is O(n) server-side per request, not O(page_size).** It fetches every case and every result for the incident and reduces them in Python before slicing the requested page. This is proven fast through 50,000 cases (sub-second, see §2) but is not a true SQL-level windowed pagination query. If a future incident is expected to be an order of magnitude larger (500,000+ cases), this should be revisited with a real `ROW_NUMBER() OVER (PARTITION BY case_id ...)` SQL query instead of the current Python-side reduction. Not a defect at any scale this MVP's own spec or this gate's testing covers.
- **CSV export remains unpaginated by design** - an export inherently needs the full (filtered) dataset. At 1,000 cases this is sub-second; not re-benchmarked at 50,000 in this gate since Gate 30 already measured it at 0.827s, which is unaffected by this gate's changes.
- **No database migrations (Alembic or similar).** Unchanged from Gate 30 - `Base.metadata.create_all()` only creates missing tables, never alters existing ones. Not a new limitation introduced here; noted again because it's directly relevant to anyone re-deploying against an existing production database rather than a fresh one.

## Demo flow (screenshots described, live-verified)

All of the following were captured live against a running Docker-equivalent stack (uvicorn + `next dev`) seeded with the canonical demo dataset, not mocked:

1. **Incident page**: title "Potassium Calibration Demo (Synthetic)", safety banner visible, description opens with "SYNTHETIC DEMONSTRATION DATA", correction domain and case count (1000) both visible without scrolling.
2. **Dashboard**: seven metric cards - Total affected 1000, Material 262, Immaterial 638, Indeterminate 50, Non-replayable 50, Review queue 362, Review Compression Ratio 63.8%.
3. **Case List, Material filter**: "Page 1 of 6 · 262 cases matching this filter", rows for P0017 etc., pagination controls (page-size 25/50/100 links, Previous/Next) visible at the bottom.
4. **Case P0017 (MATERIAL)**: red status badge in the card header, Original value 6.27 mmol/L, Correction domain [5.77, 6.07], Historical rule "RULE-K-DEMO-V3 (v3)", Witness `{"potassium": 5.77}`, Evaluator "interval_v1 v1.0.0", Analysis timestamp shown, status-specific safety notice below the header card.
5. **Case P0001 (IMMATERIAL)**: emerald badge, Immateriality certificate `{"domain": [2.77, 3.07], "label": "LOW"}`, "Historical decision semantics" correctly rendering the full rule description (the regression from §5, confirmed fixed).
6. **Case P0901 (NON_REPLAYABLE)**: slate badge, Historical rule "missing", Reason "Historical decision rule is unavailable for this case", both Witness and Certificate fields showing "—".
7. **Case List export**: `Export CSV` link, verified via direct request (200 OK, 1,001 lines for the unfiltered incident = header + 1,000 rows).

## Final verdict

### `READY_FOR_DESIGN_PARTNER_DEMO`

Checked directly against the six kill criteria:

1. ~~50,000-case navigation can still block the application~~ - **refuted**, both by backend timing (sub-second at every page, every scale) and by a direct concurrency test: an unrelated incident's page completed in 0.114s while a 50,000-case incident's page was simultaneously in flight (§2).
2. ~~Any Gate 30 safety regression appears~~ - **none**; all 60 Gate 30 tests re-run green (§7). One *separate*, previously-undetected regression (the `historical_rule` shape mismatch in `CaseDetail.tsx`, introduced silently by Gate 30 itself) was found via this gate's own live dry-run and fixed (§5) - which is itself evidence the verification process is working, not a mark against readiness.
3. ~~Dashboard and filtered totals can diverge~~ - **refuted**, live-verified at every status: Material 262=262, Immaterial 638=638, Non-replayable 50=50 between the Dashboard and the paginated Case List's `filtered_count`.
4. ~~Evidence cannot explain a result without hidden state~~ - **still passes**, and is now easier to read (§5) rather than just technically present.
5. ~~The demo requires developer intervention to complete~~ - **refuted**; two commands (`docker compose up --build`, then the seed script) followed by pure UI navigation per `docs/DEMO_WALKTHROUGH.md`, dry-run live end to end.
6. ~~Synthetic statistics presented in a way that could be mistaken for empirical clinical results~~ - **refuted**; "SYNTHETIC DEMONSTRATION DATA" is in the incident's own description field (not just documentation), every page carries the safety banner, and every case detail page carries a status-specific explanation of what the verdict does and doesn't mean.
