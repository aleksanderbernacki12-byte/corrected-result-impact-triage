"""Gate 31 section 3: the polished, canonical external-demo dataset,
`potassium_calibration_demo` - 1,000 cases, all four MaterialityStatus
values represented with a plausible-but-synthetic distribution.

Reuses generate_potassium_incident.py's generate_cases()/write_sample_data()
(same generation logic, same 5%/5% NON_REPLAYABLE/INDETERMINATE split that
already produces a genuine mix, see tests/test_synthetic_potassium_incident.py)
against demo-specific Incident/HistoricalRule objects whose id, name, and
description make clear - in the data itself, not just documentation - that
this is a synthetic demonstration dataset, not real patient data.

    python -m scripts.generate_potassium_calibration_demo
"""

from datetime import datetime, timezone
from pathlib import Path

from app.domain.corrections import RelativeIntervalCorrection
from app.domain.models import HistoricalRule, Incident
from app.domain.rules import ConjunctionCondition, ConjunctionRule, IntervalBand, IntervalRule
from scripts.generate_potassium_incident import generate_cases, write_sample_data

TOTAL_CASES = 1000
SEED = 20260931

OUTPUT_DIR = Path(__file__).resolve().parents[2] / "sample_data" / "potassium_calibration_demo"

SYNTHETIC_DATA_NOTICE = (
    "SYNTHETIC DEMONSTRATION DATA. Every case, timestamp, and value in this "
    "incident is generated, not observed. Distributions are chosen to be "
    "plausible for a real potassium calibration incident, but none of these "
    "numbers are empirical measurements, and this dataset must not be "
    "presented or cited as real-world clinical evidence."
)


def build_demo_incident() -> Incident:
    return Incident(
        id="POTASSIUM-CALIBRATION-DEMO",
        name="Potassium Calibration Demo (Synthetic)",
        description=(
            f"{SYNTHETIC_DATA_NOTICE} Narrative: analyzer ANALYZER-DEMO-7 "
            "produced potassium results with a documented positive "
            "calibration bias during a defined historical window; "
            "true potassium = reported potassium - [0.2, 0.5] mmol/L."
        ),
        analyte="K",
        instrument_id="ANALYZER-DEMO-7",
        affected_start=datetime(2026, 2, 1, tzinfo=timezone.utc),
        affected_end=datetime(2026, 2, 4, tzinfo=timezone.utc),
        correction=RelativeIntervalCorrection(subtract_min=0.2, subtract_max=0.5),
        source_document="Synthetic canonical demo dataset (Gate 31 section 3) - not real patient data",
    )


def build_demo_rule() -> HistoricalRule:
    return HistoricalRule(
        id="RULE-K-DEMO-V3",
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
        source="Synthetic demo reference interval, version 3 of a versioned rule history - not a real lab's reference range",
    )


def build_demo_review_rule() -> HistoricalRule:
    """Same role as generate_potassium_incident.py's review rule: a
    multi-analyte rule with no evaluator, so a fraction of demo cases
    genuinely and honestly produce INDETERMINATE rather than a faked one."""
    return HistoricalRule(
        id="RULE-REVIEW-DEMO-1",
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
        source="Synthetic multi-analyte rule - no evaluator exists for it, deliberately demonstrates INDETERMINATE",
    )


def main() -> None:
    incident = build_demo_incident()
    demo_rule = build_demo_rule()
    review_rule = build_demo_review_rule()
    cases = generate_cases(incident, demo_rule, review_rule, total=TOTAL_CASES, seed=SEED)
    write_sample_data(incident, [demo_rule, review_rule], cases, output_dir=OUTPUT_DIR)
    # write_sample_data() always names the CSV "potassium_incident.csv" -
    # rename to match the sample_data/gate30/<id>/cases.csv convention.
    (OUTPUT_DIR / "potassium_incident.csv").rename(OUTPUT_DIR / "cases.csv")
    print(f"Wrote {len(cases)} cases and 2 rules to {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
