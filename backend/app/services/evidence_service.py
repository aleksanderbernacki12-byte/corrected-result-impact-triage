import csv
import io
import json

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
    if resolve_domain is not None:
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
        original={field_name: case.original_value},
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


def export_results_csv(results: list[AnalysisResult]) -> str:
    """CSV export of analysis results (PROJECT_CONTEXT.md section 23, Phase
    6). witness/certificate are nested objects, so they're serialized as
    JSON text within their cell rather than flattened - keeps the export
    lossless without guessing at which witness/certificate keys to promote
    to columns."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_COLUMNS)
    writer.writeheader()
    for result in results:
        writer.writerow(
            {
                "id": result.id,
                "incident_id": result.incident_id,
                "case_id": result.case_id,
                "historical_rule_id": result.historical_rule_id or "",
                "correction_hash": result.correction_hash,
                "created_at": result.created_at.isoformat(),
                "status": result.status.value,
                "reason": result.reason,
                "witness": json.dumps(result.witness) if result.witness is not None else "",
                "certificate": json.dumps(result.certificate) if result.certificate is not None else "",
                "evaluator": result.evaluator,
                "evaluator_version": result.evaluator_version,
            }
        )
    return buffer.getvalue()
