from app.domain.enums import MaterialityStatus
from app.domain.results import MaterialityResult


def test_materiality_status_has_exactly_the_four_required_values():
    assert {s.value for s in MaterialityStatus} == {
        "MATERIAL",
        "IMMATERIAL",
        "INDETERMINATE",
        "NON_REPLAYABLE",
    }


def test_materiality_result_requires_status_reason_and_evaluator():
    result = MaterialityResult(
        status=MaterialityStatus.MATERIAL,
        reason="Correction domain crosses historical HIGH threshold",
        witness={"potassium": 4.9},
        evaluator="threshold_v1",
        evaluator_version="1.0.0",
    )
    assert result.status == MaterialityStatus.MATERIAL
    assert result.witness == {"potassium": 4.9}
    assert result.certificate is None


def test_materiality_result_serializes_status_as_plain_string():
    result = MaterialityResult(
        status=MaterialityStatus.IMMATERIAL,
        reason="All corrected values remain in the historical routine interval",
        certificate={"domain": [3.9, 4.2], "historical_interval": [3.5, 5.0]},
        evaluator="interval_v1",
        evaluator_version="1.0.0",
    )
    assert result.model_dump()["status"] == "IMMATERIAL"
