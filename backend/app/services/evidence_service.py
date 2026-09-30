import csv
import io
import json
from typing import Any

from app.csv_safety import spreadsheet_safe
from app.domain.models import AnalysisResult, EvidencePackage, HistoricalCase, HistoricalRule, Incident

CSV_COLUMNS = [
    "id",
    "incident_id",
    "case_id",
    "historical_rule_id",
    "correction_hash",
    "created_at",
    "status",
    "reason",
    "witness",
    "certificate",
    "evaluator",
    "evaluator_version",
    "case_timestamp",
    "original_value",
    "censoring",
    "unit",
    "correction_domain",
    "historical_rule_version",
    "historical_output",
]


def build_evidence_package(
    result: AnalysisResult,
    case: HistoricalCase,
    incident: Incident,
    rule: HistoricalRule | None,
) -> EvidencePackage:
    field_name = getattr(rule.definition, "field", incident.analyte) if rule is not None else incident.analyte

    resolve_domain = getattr(incident.correction, "resolve_domain", None)
    correction_domain = None
    # A relative correction applied to a reporting limit would look like a real range.
    if resolve_domain is not None and case.censoring is None:
        lo, hi = resolve_domain(case.original_value)
        correction_domain = {field_name: [lo, hi]}

    historical_rule = None
    if rule is not None:
        historical_rule = {
            "id": rule.id,
            "version": rule.version,
            "valid_from": rule.valid_from.isoformat(),
            "valid_to": rule.valid_to.isoformat() if rule.valid_to is not None else None,
            "unit": rule.unit,
            "source": rule.source,
            "definition": rule.definition.model_dump(mode="json"),
        }

    return EvidencePackage(
        case_id=case.id,
        incident_id=incident.id,
        original={field_name: case.reported_value},
        correction_domain=correction_domain,
        historical_rule=historical_rule,
        historical_output=case.historical_output,
        analysis={
            "status": result.status.value,
            "reason": result.reason,
            "witness": result.witness,
            "certificate": result.certificate,
            "evaluator": result.evaluator,
            "evaluator_version": result.evaluator_version,
        },
        analysis_timestamp=result.created_at,
    )


def _json_cell(value: Any) -> str:
    return json.dumps(_without_float_noise(value)) if value is not None else ""


def _without_float_noise(value: Any) -> Any:
    # Relative corrections subtract in binary floating point (6.27 - 0.2 is
    # 6.069999999999999); 12 significant digits drops that noise and keeps
    # every digit a lab actually reports.
    if isinstance(value, float):
        return float(f"{value:.12g}")
    if isinstance(value, list):
        return [_without_float_noise(item) for item in value]
    if isinstance(value, dict):
        return {key: _without_float_noise(item) for key, item in value.items()}
    return value


def export_results_csv(entries: list[tuple[AnalysisResult, HistoricalCase, EvidencePackage]]) -> str:
    """CSV export of analysis results (PROJECT_CONTEXT.md section 23, Phase
    6). witness/certificate/correction_domain are nested objects, so they're
    serialized as JSON text within their cell rather than flattened - keeps
    the export lossless without guessing at which keys to promote to columns.

    Each row carries the case inputs and the evidence package's view of them
    (the same one the Case Detail page renders), so a reviewer can read any
    row without the running app."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS)
    writer.writeheader()
    for result, case, evidence in entries:
        row = {
            "id": result.id,
            "incident_id": result.incident_id,
            "case_id": result.case_id,
            "historical_rule_id": result.historical_rule_id or "",
            "correction_hash": result.correction_hash,
            "created_at": result.created_at.isoformat(),
            "status": result.status.value,
            "reason": result.reason,
            "witness": _json_cell(result.witness),
            "certificate": _json_cell(result.certificate),
            "evaluator": result.evaluator,
            "evaluator_version": result.evaluator_version,
            "case_timestamp": case.timestamp.isoformat(),
            # Numeric even when censored, so scripts can read the column as numbers.
            "original_value": case.original_value,
            "censoring": case.censoring or "",
            "unit": case.unit,
            "correction_domain": _json_cell(evidence.correction_domain),
            "historical_rule_version": evidence.historical_rule["version"] if evidence.historical_rule is not None else "",
            "historical_output": case.historical_output,
        }
        writer.writerow({column: spreadsheet_safe(value) for column, value in row.items()})
    return buffer.getvalue()
