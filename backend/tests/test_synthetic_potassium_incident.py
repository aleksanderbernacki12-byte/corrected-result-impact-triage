"""Phase 4: generate 500-1000 potassium cases and confirm a full incident run
produces all four MaterialityStatus values (PROJECT_CONTEXT.md section 23)."""

import csv
import io

from app.domain.enums import MaterialityStatus
from app.services.analysis_service import analyze_incident
from app.services.import_service import parse_cases_csv
from scripts.generate_potassium_incident import (
    CSV_FIELDNAMES,
    build_incident,
    build_potassium_rule,
    build_review_rule,
    generate_cases,
    write_sample_data,
)


def test_generate_cases_produces_a_count_within_the_required_range():
    incident = build_incident()
    cases = generate_cases(incident, build_potassium_rule(), build_review_rule())

    assert 500 <= len(cases) <= 1000


def test_generate_cases_is_deterministic_for_a_given_seed():
    incident = build_incident()
    potassium_rule = build_potassium_rule()
    review_rule = build_review_rule()

    first = generate_cases(incident, potassium_rule, review_rule, seed=42)
    second = generate_cases(incident, potassium_rule, review_rule, seed=42)

    assert [c.id for c in first] == [c.id for c in second]
    assert [c.original_value for c in first] == [c.original_value for c in second]


def test_normal_cases_historical_output_always_agrees_with_the_rule():
    # Otherwise analysis_service's undocumented-override check would route
    # them to NON_REPLAYABLE instead of the intended MATERIAL/IMMATERIAL mix.
    incident = build_incident()
    potassium_rule = build_potassium_rule()
    review_rule = build_review_rule()
    cases = generate_cases(incident, potassium_rule, review_rule)

    normal_cases = [c for c in cases if c.historical_rule_id == potassium_rule.id]
    assert normal_cases  # sanity: the bucket isn't empty
    for case in normal_cases:
        assert case.historical_output == potassium_rule.definition.label_for(case.original_value)


def test_full_synthetic_incident_analysis_produces_all_four_statuses():
    incident = build_incident()
    potassium_rule = build_potassium_rule()
    review_rule = build_review_rule()
    cases = generate_cases(incident, potassium_rule, review_rule)

    results = analyze_incident(incident=incident, cases=cases, historical_rules=[potassium_rule, review_rule])

    assert len(results) == len(cases)
    statuses = {r.status for r in results}
    assert statuses == {
        MaterialityStatus.MATERIAL,
        MaterialityStatus.IMMATERIAL,
        MaterialityStatus.INDETERMINATE,
        MaterialityStatus.NON_REPLAYABLE,
    }
    # every MATERIAL result should carry a witness (Invariant 5)
    assert all(r.witness for r in results if r.status == MaterialityStatus.MATERIAL)
    # no result was ever emitted as IMMATERIAL without a certificate (Invariant 6)
    assert all(r.certificate for r in results if r.status == MaterialityStatus.IMMATERIAL)


def test_write_sample_data_round_trips_through_the_real_csv_importer(tmp_path):
    incident = build_incident()
    potassium_rule = build_potassium_rule()
    review_rule = build_review_rule()
    cases = generate_cases(incident, potassium_rule, review_rule)

    write_sample_data(incident, [potassium_rule, review_rule], cases, output_dir=tmp_path)

    csv_path = tmp_path / "potassium_incident.csv"
    assert csv_path.exists()

    with csv_path.open() as fh:
        header = next(csv.reader(fh))
    assert header == CSV_FIELDNAMES  # matches PROJECT_CONTEXT.md section 18 exactly (no patient_ref column)

    imported = parse_cases_csv(io.StringIO(csv_path.read_text()), incident_id=incident.id)
    assert len(imported) == len(cases)
    assert {c.id for c in imported} == {c.id for c in cases}
