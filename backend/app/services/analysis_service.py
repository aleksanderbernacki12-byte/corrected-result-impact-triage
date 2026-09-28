import hashlib
import json
from datetime import datetime, timezone
from uuid import uuid4

from app.domain.corrections import Correction
from app.domain.enums import MaterialityStatus
from app.domain.models import AnalysisResult, HistoricalCase, HistoricalRule, Incident
from app.domain.results import MaterialityResult
from app.domain.rules import IntervalRule, ThresholdRule
from app.engine.evaluator import evaluate_materiality

DISPATCH_EVALUATOR_NAME = "analysis_service"
DISPATCH_EVALUATOR_VERSION = "1.0.0"


def _canonicalize(value):
    if isinstance(value, dict):
        return {key: _canonicalize(item) for key, item in sorted(value.items())}
    if isinstance(value, list):
        canonical_items = [_canonicalize(item) for item in value]
        try:
            return sorted(canonical_items)
        except TypeError:
            return canonical_items
    return value


def hash_correction(correction: Correction) -> str:
    canonical = _canonicalize(correction.model_dump(mode="json"))
    payload = json.dumps(canonical, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _resolve_rule(case: HistoricalCase, rule_registry: dict[str, HistoricalRule]) -> HistoricalRule | None:
    if case.historical_rule_id is None:
        return None
    return rule_registry.get(case.historical_rule_id)


def _censored_reason(case: HistoricalCase) -> str | None:
    if case.censoring is None:
        return None
    return (
        f"Original value '{case.reported_value}' is censored (below/above a reporting limit); "
        f"it can't be replayed as an exact value - review manually"
    )


def _unit_mismatch_reason(rule: HistoricalRule, case: HistoricalCase) -> str | None:
    if rule.unit is None and isinstance(rule.definition, (IntervalRule, ThresholdRule)):
        return (
            f"Historical rule '{rule.id}' has no documented unit, so case unit "
            f"'{case.unit}' cannot be confirmed to match its numeric bands"
        )
    if rule.unit is None or case.unit is None:
        return None
    if rule.unit.strip().casefold() == case.unit.strip().casefold():
        return None
    return (
        f"Case unit '{case.unit}' does not match historical rule '{rule.id}' unit "
        f"'{rule.unit}'; refusing to compare across units"
    )


def _outside_validity_window_reason(rule: HistoricalRule, case: HistoricalCase) -> str | None:
    if case.timestamp < rule.valid_from:
        return (
            f"Case timestamp {case.timestamp.isoformat()} is before rule '{rule.id}' "
            f"became valid ({rule.valid_from.isoformat()})"
        )
    if rule.valid_to is not None and case.timestamp >= rule.valid_to:
        return (
            f"Case timestamp {case.timestamp.isoformat()} is on or after rule '{rule.id}' "
            f"stopped being valid ({rule.valid_to.isoformat()})"
        )
    return None


def _undocumented_override_reason(rule: HistoricalRule, case: HistoricalCase) -> str | None:
    label_for = getattr(rule.definition, "label_for", None)
    if label_for is None:
        return None
    recomputed = label_for(case.original_value)
    if recomputed != case.historical_output:
        return (
            f"Recorded historical_output '{case.historical_output}' does not match "
            f"reapplying rule '{rule.id}' to the original value (got '{recomputed}'); "
            f"likely an undocumented override"
        )
    return None


def analyze_case(
    case: HistoricalCase,
    incident: Incident,
    historical_rules: list[HistoricalRule],
) -> AnalysisResult:
    rule_registry = {rule.id: rule for rule in historical_rules}
    rule = _resolve_rule(case, rule_registry)

    fail_closed_reason = _censored_reason(case)
    if fail_closed_reason is None and rule is not None:
        fail_closed_reason = (
            _unit_mismatch_reason(rule, case)
            or _outside_validity_window_reason(rule, case)
            or _undocumented_override_reason(rule, case)
        )
    if fail_closed_reason is not None:
        result = MaterialityResult(
            status=MaterialityStatus.NON_REPLAYABLE,
            reason=fail_closed_reason,
            evaluator=DISPATCH_EVALUATOR_NAME,
            evaluator_version=DISPATCH_EVALUATOR_VERSION,
        )
        return AnalysisResult(
            id=str(uuid4()),
            incident_id=incident.id,
            case_id=case.id,
            historical_rule_id=rule.id if rule is not None else None,
            correction_hash=hash_correction(incident.correction),
            created_at=datetime.now(timezone.utc),
            **result.model_dump(),
        )

    result = evaluate_materiality(
        historical_decision=rule.definition if rule is not None else None,
        correction=incident.correction,
        original_input=case.original_value,
    )
    return AnalysisResult(
        id=str(uuid4()),
        incident_id=incident.id,
        case_id=case.id,
        historical_rule_id=rule.id if rule is not None else None,
        correction_hash=hash_correction(incident.correction),
        created_at=datetime.now(timezone.utc),
        **result.model_dump(),
    )


def analyze_incident(
    incident: Incident,
    cases: list[HistoricalCase],
    historical_rules: list[HistoricalRule],
) -> list[AnalysisResult]:
    return [analyze_case(case=case, incident=incident, historical_rules=historical_rules) for case in cases]
