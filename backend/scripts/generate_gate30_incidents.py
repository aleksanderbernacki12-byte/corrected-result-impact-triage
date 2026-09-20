"""Gate 30 section 3: six additional synthetic incidents (>=100 cases each),
each targeting one specific adversarial scenario the potassium demo
(generate_potassium_incident.py) doesn't exercise on its own:

  A. positive calibration bias      (RelativeIntervalCorrection, subtract > 0)
  B. negative calibration bias      (RelativeIntervalCorrection, subtract < 0)
  C. exact-value correction         (ExactCorrection to one certified value)
  D. rule-version change mid-window (two HistoricalRule versions, plus a few
                                      deliberately mislabeled cases to prove
                                      the valid_from/valid_to guard fires)
  E. missing-rule incident          (historical_rule_id null or unknown)
  F. unsupported correction         (CategoricalCorrection against an
                                      IntervalRule - no evaluator supports it)

Pure generation functions take no I/O, matching generate_potassium_incident.py's
style (see tests/test_gate30_synthetic_incidents.py). Run directly to write
sample_data/gate30/<incident_id>/{incident.json,historical_rules.json,cases.csv}:

    python -m scripts.generate_gate30_incidents
"""

import csv
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.domain.corrections import CategoricalCorrection, ExactCorrection, RelativeIntervalCorrection
from app.domain.models import HistoricalCase, HistoricalRule, Incident
from app.domain.rules import IntervalBand, IntervalRule

SEED = 20260930
CASES_PER_INCIDENT = 120

SAMPLE_DATA_DIR = Path(__file__).resolve().parents[2] / "sample_data" / "gate30"

CSV_FIELDNAMES = [
    "case_id",
    "timestamp",
    "analyte",
    "original_value",
    "unit",
    "instrument_id",
    "method_id",
    "historical_rule_id",
    "historical_output",
]


def _k_bands(routine_max: float = 5.0) -> list[IntervalBand]:
    return [
        IntervalBand(label="LOW", max=3.5, max_inclusive=False),
        IntervalBand(label="ROUTINE", min=3.5, min_inclusive=True, max=routine_max, max_inclusive=True),
        IntervalBand(label="HIGH", min=routine_max, min_inclusive=False, max=6.0, max_inclusive=False),
        IntervalBand(label="CRITICAL", min=6.0, min_inclusive=True),
    ]


def _case(
    incident: Incident,
    index: int,
    timestamp: datetime,
    original_value: float,
    historical_rule_id: str | None,
    historical_output: str,
    unit: str = "mmol/L",
) -> HistoricalCase:
    return HistoricalCase(
        id=f"{incident.id}-{index:04d}",
        incident_id=incident.id,
        patient_ref=f"{incident.id}-{index:04d}",
        timestamp=timestamp,
        analyte=incident.analyte,
        original_value=original_value,
        unit=unit,
        instrument_id=incident.instrument_id,
        historical_rule_id=historical_rule_id,
        historical_output=historical_output,
    )


def _spread_timestamps(incident: Incident, total: int) -> list[datetime]:
    span = (incident.affected_end - incident.affected_start).total_seconds()
    return [incident.affected_start + timedelta(seconds=int(i * span / total)) for i in range(total)]


# --- A. Positive calibration bias --------------------------------------------


def build_incident_a() -> Incident:
    return Incident(
        id="INC-GATE30-A",
        name="Gate 30 A: positive calibration bias",
        description="Analyzer read potassium high; true = reported - [0.3, 0.6] mmol/L.",
        analyte="K",
        instrument_id="ANALYZER-GATE30-A",
        affected_start=datetime(2026, 3, 1, tzinfo=timezone.utc),
        affected_end=datetime(2026, 3, 3, tzinfo=timezone.utc),
        correction=RelativeIntervalCorrection(subtract_min=0.3, subtract_max=0.6),
    )


def build_rule_a() -> HistoricalRule:
    return HistoricalRule(
        id="RULE-GATE30-A",
        version="1",
        valid_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
        unit="mmol/L",
        definition=IntervalRule(field="potassium", bands=_k_bands()),
    )


def generate_cases_a(incident: Incident, rule: HistoricalRule, total: int = CASES_PER_INCIDENT) -> list[HistoricalCase]:
    rng = random.Random(SEED + 1)
    timestamps = _spread_timestamps(incident, total)
    cases = []
    for i, ts in enumerate(timestamps):
        value = round(rng.uniform(2.5, 7.5), 2)
        cases.append(_case(incident, i, ts, value, rule.id, rule.definition.label_for(value)))
    return cases


# --- B. Negative calibration bias --------------------------------------------


def build_incident_b() -> Incident:
    return Incident(
        id="INC-GATE30-B",
        name="Gate 30 B: negative calibration bias",
        description="Analyzer read potassium low; true = reported + [0.3, 0.6] mmol/L.",
        analyte="K",
        instrument_id="ANALYZER-GATE30-B",
        affected_start=datetime(2026, 3, 5, tzinfo=timezone.utc),
        affected_end=datetime(2026, 3, 7, tzinfo=timezone.utc),
        correction=RelativeIntervalCorrection(subtract_min=-0.6, subtract_max=-0.3),
    )


def build_rule_b() -> HistoricalRule:
    return HistoricalRule(
        id="RULE-GATE30-B",
        version="1",
        valid_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
        unit="mmol/L",
        definition=IntervalRule(field="potassium", bands=_k_bands()),
    )


def generate_cases_b(incident: Incident, rule: HistoricalRule, total: int = CASES_PER_INCIDENT) -> list[HistoricalCase]:
    rng = random.Random(SEED + 2)
    timestamps = _spread_timestamps(incident, total)
    cases = []
    for i, ts in enumerate(timestamps):
        value = round(rng.uniform(2.5, 7.5), 2)
        cases.append(_case(incident, i, ts, value, rule.id, rule.definition.label_for(value)))
    return cases


# --- C. Exact-value correction -----------------------------------------------


def build_incident_c() -> Incident:
    return Incident(
        id="INC-GATE30-C",
        name="Gate 30 C: mislabeled calibrator batch (exact-value correction)",
        description=(
            "A batch of calibrator material was run and reported as patient results; "
            "every affected result's true value is the calibrator's certified value, 4.00 mmol/L."
        ),
        analyte="K",
        instrument_id="ANALYZER-GATE30-C",
        affected_start=datetime(2026, 3, 10, tzinfo=timezone.utc),
        affected_end=datetime(2026, 3, 11, tzinfo=timezone.utc),
        correction=ExactCorrection(corrected_value=4.0),
    )


def build_rule_c() -> HistoricalRule:
    return HistoricalRule(
        id="RULE-GATE30-C",
        version="1",
        valid_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
        unit="mmol/L",
        definition=IntervalRule(field="potassium", bands=_k_bands()),
    )


def generate_cases_c(incident: Incident, rule: HistoricalRule, total: int = CASES_PER_INCIDENT) -> list[HistoricalCase]:
    rng = random.Random(SEED + 3)
    timestamps = _spread_timestamps(incident, total)
    cases = []
    for i, ts in enumerate(timestamps):
        value = round(rng.uniform(2.5, 7.5), 2)
        cases.append(_case(incident, i, ts, value, rule.id, rule.definition.label_for(value)))
    return cases


# --- D. Historical rule-version change inside the incident window -----------


def build_incident_d() -> Incident:
    return Incident(
        id="INC-GATE30-D",
        name="Gate 30 D: reference interval changed mid-incident",
        description=(
            "The lab widened the potassium ROUTINE upper bound from 5.0 to 5.2 mmol/L "
            "partway through the affected window; true = reported - [0.2, 0.4] mmol/L."
        ),
        analyte="K",
        instrument_id="ANALYZER-GATE30-D",
        affected_start=datetime(2026, 3, 15, tzinfo=timezone.utc),
        affected_end=datetime(2026, 3, 19, tzinfo=timezone.utc),
        correction=RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.4),
    )


def build_rules_d(incident: Incident) -> tuple[HistoricalRule, HistoricalRule]:
    midpoint = incident.affected_start + (incident.affected_end - incident.affected_start) / 2
    rule_v1 = HistoricalRule(
        id="RULE-GATE30-D-V1",
        version="1",
        valid_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
        valid_to=midpoint,
        unit="mmol/L",
        definition=IntervalRule(field="potassium", bands=_k_bands(routine_max=5.0)),
    )
    rule_v2 = HistoricalRule(
        id="RULE-GATE30-D-V2",
        version="2",
        valid_from=midpoint,
        valid_to=None,
        unit="mmol/L",
        definition=IntervalRule(field="potassium", bands=_k_bands(routine_max=5.2)),
    )
    return rule_v1, rule_v2


def generate_cases_d(
    incident: Incident, rule_v1: HistoricalRule, rule_v2: HistoricalRule, total: int = CASES_PER_INCIDENT
) -> list[HistoricalCase]:
    """The first half of cases falls before the version change and must use
    V1; the second half falls after and must use V2. A handful (indices 5 and
    -5 relative to the midpoint) are deliberately given the WRONG version's
    id for their timestamp, to prove the valid_from/valid_to guard actually
    rejects a mismatched version rather than silently applying it."""
    rng = random.Random(SEED + 4)
    timestamps = _spread_timestamps(incident, total)
    midpoint_index = total // 2
    cases = []
    for i, ts in enumerate(timestamps):
        value = round(rng.uniform(2.5, 7.5), 2)
        correct_rule = rule_v1 if i < midpoint_index else rule_v2
        # Deliberately mislabel a few cases right around the boundary with
        # the OTHER version's id, to exercise the validity-window guard.
        if i in (midpoint_index - 3, midpoint_index - 2, midpoint_index + 2, midpoint_index + 3):
            wrong_rule = rule_v2 if correct_rule is rule_v1 else rule_v1
            cases.append(_case(incident, i, ts, value, wrong_rule.id, correct_rule.definition.label_for(value)))
        else:
            cases.append(_case(incident, i, ts, value, correct_rule.id, correct_rule.definition.label_for(value)))
    return cases


# --- E. Missing-rule incident -------------------------------------------------


def build_incident_e() -> Incident:
    return Incident(
        id="INC-GATE30-E",
        name="Gate 30 E: historical rule records lost",
        description="A subset of cases have no recoverable historical decision rule.",
        analyte="K",
        instrument_id="ANALYZER-GATE30-E",
        affected_start=datetime(2026, 3, 20, tzinfo=timezone.utc),
        affected_end=datetime(2026, 3, 21, tzinfo=timezone.utc),
        correction=RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
    )


def build_rule_e() -> HistoricalRule:
    """Exists in the registry but is NOT referenced by any case - proves a
    missing historical_rule_id never falls back to "the" rule just because
    exactly one rule happens to be available."""
    return HistoricalRule(
        id="RULE-GATE30-E",
        version="1",
        valid_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
        unit="mmol/L",
        definition=IntervalRule(field="potassium", bands=_k_bands()),
    )


def generate_cases_e(incident: Incident, total: int = CASES_PER_INCIDENT) -> list[HistoricalCase]:
    rng = random.Random(SEED + 5)
    timestamps = _spread_timestamps(incident, total)
    cases = []
    for i, ts in enumerate(timestamps):
        value = round(rng.uniform(2.5, 7.5), 2)
        # ~5/6 have no rule id at all, ~1/6 reference an id that was never persisted
        rule_id = None if i % 6 != 0 else "RULE-GATE30-E-DOES-NOT-EXIST"
        cases.append(_case(incident, i, ts, value, rule_id, "ROUTINE"))
    return cases


# --- F. Unsupported correction semantics -------------------------------------


def build_incident_f() -> Incident:
    return Incident(
        id="INC-GATE30-F",
        name="Gate 30 F: unsupported correction semantics",
        description=(
            "Correction is categorical (repeat/reject the result), not a numeric "
            "domain - no evaluator can compare that against a numeric interval rule."
        ),
        analyte="K",
        instrument_id="ANALYZER-GATE30-F",
        affected_start=datetime(2026, 3, 25, tzinfo=timezone.utc),
        affected_end=datetime(2026, 3, 26, tzinfo=timezone.utc),
        correction=CategoricalCorrection(admissible_categories={"REPEAT", "REJECT"}),
    )


def build_rule_f() -> HistoricalRule:
    return HistoricalRule(
        id="RULE-GATE30-F",
        version="1",
        valid_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
        unit="mmol/L",
        definition=IntervalRule(field="potassium", bands=_k_bands()),
    )


def generate_cases_f(incident: Incident, rule: HistoricalRule, total: int = CASES_PER_INCIDENT) -> list[HistoricalCase]:
    rng = random.Random(SEED + 6)
    timestamps = _spread_timestamps(incident, total)
    cases = []
    for i, ts in enumerate(timestamps):
        value = round(rng.uniform(2.5, 7.5), 2)
        cases.append(_case(incident, i, ts, value, rule.id, rule.definition.label_for(value)))
    return cases


# --- assembly / I/O -----------------------------------------------------------

INCIDENTS = {
    "A": lambda: (build_incident_a(), [build_rule_a()]),
    "B": lambda: (build_incident_b(), [build_rule_b()]),
    "C": lambda: (build_incident_c(), [build_rule_c()]),
    "E": lambda: (build_incident_e(), [build_rule_e()]),
    "F": lambda: (build_incident_f(), [build_rule_f()]),
}


def build_all() -> dict[str, tuple[Incident, list[HistoricalRule], list[HistoricalCase]]]:
    result: dict[str, tuple[Incident, list[HistoricalRule], list[HistoricalCase]]] = {}

    incident_a, rules_a = INCIDENTS["A"]()
    result["A"] = (incident_a, rules_a, generate_cases_a(incident_a, rules_a[0]))

    incident_b, rules_b = INCIDENTS["B"]()
    result["B"] = (incident_b, rules_b, generate_cases_b(incident_b, rules_b[0]))

    incident_c, rules_c = INCIDENTS["C"]()
    result["C"] = (incident_c, rules_c, generate_cases_c(incident_c, rules_c[0]))

    incident_d = build_incident_d()
    rule_v1, rule_v2 = build_rules_d(incident_d)
    result["D"] = (incident_d, [rule_v1, rule_v2], generate_cases_d(incident_d, rule_v1, rule_v2))

    incident_e, rules_e = INCIDENTS["E"]()
    result["E"] = (incident_e, rules_e, generate_cases_e(incident_e))

    incident_f, rules_f = INCIDENTS["F"]()
    result["F"] = (incident_f, rules_f, generate_cases_f(incident_f, rules_f[0]))

    return result


def write_incident(
    incident: Incident, rules: list[HistoricalRule], cases: list[HistoricalCase], output_dir: Path = SAMPLE_DATA_DIR
) -> None:
    incident_dir = output_dir / incident.id
    incident_dir.mkdir(parents=True, exist_ok=True)

    (incident_dir / "incident.json").write_text(incident.model_dump_json(indent=2) + "\n")
    (incident_dir / "historical_rules.json").write_text(
        json.dumps([rule.model_dump(mode="json") for rule in rules], indent=2) + "\n"
    )
    with (incident_dir / "cases.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDNAMES)
        writer.writeheader()
        for case in cases:
            writer.writerow(
                {
                    "case_id": case.id,
                    "timestamp": case.timestamp.isoformat().replace("+00:00", "Z"),
                    "analyte": case.analyte,
                    "original_value": case.original_value,
                    "unit": case.unit,
                    "instrument_id": case.instrument_id,
                    "method_id": case.method_id or "",
                    "historical_rule_id": case.historical_rule_id or "",
                    "historical_output": case.historical_output,
                }
            )


def main() -> None:
    all_incidents = build_all()
    for key, (incident, rules, cases) in all_incidents.items():
        write_incident(incident, rules, cases)
        print(f"{key}: wrote {len(cases)} cases, {len(rules)} rule(s) -> {SAMPLE_DATA_DIR / incident.id}")


if __name__ == "__main__":
    main()
