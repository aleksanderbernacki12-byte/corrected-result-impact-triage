"""Generates the synthetic potassium calibration incident (PROJECT_CONTEXT.md
sections 15-18): a demo Incident, its HistoricalRules, and 500-1000
HistoricalCase rows, deliberately mixed so the resulting analysis exercises
all four MaterialityStatus values.

Pure generation logic lives in build_incident/build_potassium_rule/
build_review_rule/generate_cases, with no filesystem I/O, so it can be
exercised directly and quickly in tests (see
tests/test_synthetic_potassium_incident.py). Run this file directly to write
the actual sample_data/ files checked into the repo:

    python -m scripts.generate_potassium_incident
"""

import csv
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.domain.corrections import RelativeIntervalCorrection
from app.domain.models import HistoricalCase, HistoricalRule, Incident
from app.domain.rules import ConjunctionCondition, ConjunctionRule, IntervalBand, IntervalRule

SEED = 20260120
TOTAL_CASES = 600
NON_REPLAYABLE_FRACTION = 0.05
INDETERMINATE_FRACTION = 0.05

SAMPLE_DATA_DIR = Path(__file__).resolve().parents[2] / "sample_data"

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


def build_incident() -> Incident:
    return Incident(
        id="INC-K-001",
        name="Potassium calibration bias",
        description=(
            "Analyzer ANALYZER-7 produced potassium values with a positive "
            "bias for 48 hours; true potassium = reported - [0.2, 0.5] mmol/L."
        ),
        analyte="K",
        instrument_id="ANALYZER-7",
        affected_start=datetime(2026, 1, 10, tzinfo=timezone.utc),
        affected_end=datetime(2026, 1, 12, tzinfo=timezone.utc),
        correction=RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
        source_document="Synthetic demo incident (PROJECT_CONTEXT.md section 15)",
    )


def build_potassium_rule() -> HistoricalRule:
    return HistoricalRule(
        id="RULE-K-V3",
        version="3",
        valid_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
        unit="mmol/L",
        definition=IntervalRule(
            field="potassium",
            bands=[
                IntervalBand(label="LOW", max=3.5, max_inclusive=False),
                IntervalBand(label="ROUTINE", min=3.5, min_inclusive=True, max=5.0, max_inclusive=True),
                IntervalBand(label="HIGH", min=5.0, min_inclusive=False, max=6.0, max_inclusive=False),
                IntervalBand(label="CRITICAL", min=6.0, min_inclusive=True),
            ],
        ),
        source="Synthetic demo reference interval (PROJECT_CONTEXT.md section 16)",
    )


def build_review_rule() -> HistoricalRule:
    """A multi-analyte rule with no evaluator yet (PROJECT_CONTEXT.md section
    6's ConjunctionRule example). Cases referencing this deliberately produce
    INDETERMINATE, not a crash or a false IMMATERIAL."""
    return HistoricalRule(
        id="RULE-REVIEW-CONJ-1",
        version="1",
        valid_from=datetime(2025, 1, 1, tzinfo=timezone.utc),
        definition=ConjunctionRule(
            conditions=[
                ConjunctionCondition(field="potassium", operator=">", threshold=5.0),
                ConjunctionCondition(field="creatinine", operator=">", threshold=120),
            ],
            true_label="REVIEW",
            false_label="NO_REVIEW",
        ),
        source=(
            "Synthetic multi-analyte rule (PROJECT_CONTEXT.md section 6) - "
            "no evaluator exists for it yet, deliberately demonstrates INDETERMINATE"
        ),
    )


def generate_cases(
    incident: Incident,
    potassium_rule: HistoricalRule,
    review_rule: HistoricalRule,
    total: int = TOTAL_CASES,
    seed: int = SEED,
) -> list[HistoricalCase]:
    rng = random.Random(seed)
    non_replayable_count = round(total * NON_REPLAYABLE_FRACTION)
    indeterminate_count = round(total * INDETERMINATE_FRACTION)
    normal_count = total - non_replayable_count - indeterminate_count

    cases: list[HistoricalCase] = []
    seconds_per_case = (incident.affected_end - incident.affected_start).total_seconds() / total

    def make_case(
        index: int, historical_rule_id: str | None, historical_output: str, original_value: float | None = None
    ) -> HistoricalCase:
        if original_value is None:
            original_value = round(rng.uniform(2.5, 7.5), 2)
        return HistoricalCase(
            id=f"P{index:04d}",
            incident_id=incident.id,
            patient_ref=f"SYN-{index:04d}",
            timestamp=incident.affected_start + timedelta(seconds=int(index * seconds_per_case)),
            analyte="K",
            original_value=original_value,
            unit="mmol/L",
            instrument_id=incident.instrument_id,
            method_id="METHOD-K-01",
            historical_rule_id=historical_rule_id,
            historical_output=historical_output,
        )

    index = 0
    for _ in range(normal_count):
        index += 1
        # historical_output is derived from the rule itself so it always
        # agrees with a reapplication of RULE-K-V3 (analysis_service's
        # undocumented-override check would otherwise route these to
        # NON_REPLAYABLE instead of the intended MATERIAL/IMMATERIAL split).
        value = round(rng.uniform(2.5, 7.5), 2)
        cases.append(make_case(index, potassium_rule.id, potassium_rule.definition.label_for(value), value))

    for _ in range(non_replayable_count):
        index += 1
        # Only the rule id went unrecorded - the reported output still has to
        # match the value, or a lab reviewer sees e.g. 6.8 mmol/L -> ROUTINE.
        value = round(rng.uniform(2.5, 7.5), 2)
        cases.append(
            make_case(index, historical_rule_id=None, historical_output=potassium_rule.definition.label_for(value), original_value=value)
        )

    for _ in range(indeterminate_count):
        index += 1
        cases.append(make_case(index, historical_rule_id=review_rule.id, historical_output="NO_REVIEW"))

    rng.shuffle(cases)
    return cases


def write_sample_data(
    incident: Incident,
    rules: list[HistoricalRule],
    cases: list[HistoricalCase],
    output_dir: Path = SAMPLE_DATA_DIR,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    (output_dir / "incident.json").write_text(incident.model_dump_json(indent=2) + "\n")
    (output_dir / "historical_rules.json").write_text(
        json.dumps([rule.model_dump(mode="json") for rule in rules], indent=2) + "\n"
    )

    with (output_dir / "potassium_incident.csv").open("w", newline="") as fh:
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
    incident = build_incident()
    potassium_rule = build_potassium_rule()
    review_rule = build_review_rule()
    cases = generate_cases(incident, potassium_rule, review_rule)
    write_sample_data(incident, [potassium_rule, review_rule], cases)
    print(f"Wrote {len(cases)} cases and 2 rules to {SAMPLE_DATA_DIR}")


if __name__ == "__main__":
    main()
