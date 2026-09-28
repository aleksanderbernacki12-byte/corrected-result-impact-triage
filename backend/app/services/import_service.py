import csv
import io
import math
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.domain.models import HistoricalCase, Incident

REQUIRED_COLUMNS = [
    "case_id",
    "timestamp",
    "analyte",
    "original_value",
    "unit",
    "instrument_id",
    "historical_output",
]

# Deliberately narrower than float(): no nan/inf and no thousands separators -
# each would otherwise reach the engine as a number that doesn't mean what the
# lab reported.
_PLAIN_NUMBER = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?")
_DECIMAL_COMMA_NUMBER = re.compile(r"[+-]?\d+,\d+")
# Longest sign first, so "<=2" isn't read as "<" followed by "=2".
_CENSORING = re.compile(r"(<=|>=|<|>|≤|≥) *(.*)")
_CENSORING_SIGNS = {"≤": "<=", "≥": ">="}


class CaseImportError(ValueError):
    """Every problem found in the file, so a user can fix them in one pass.
    Nothing is imported when this is raised."""

    def __init__(self, errors: list[str]):
        super().__init__(f"{len(errors)} problem(s) in the uploaded CSV")
        self.errors = errors


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        # Swedish Windows/Excel exports are typically cp1252; it only affects
        # free-text fields, numbers and timestamps are ASCII either way.
        return data.decode("cp1252")


def _parse_value(raw: str, decimal_comma_allowed: bool) -> tuple[str | None, float] | str:
    """Returns (censoring sign, value), or an error message."""
    if raw == "":
        return "original_value is empty"
    censoring = None
    number = raw
    censored = _CENSORING.fullmatch(raw)
    if censored is not None:
        censoring = _CENSORING_SIGNS.get(censored.group(1), censored.group(1))
        number = censored.group(2)
    if decimal_comma_allowed and _DECIMAL_COMMA_NUMBER.fullmatch(number):
        number = number.replace(",", ".")
    if not _PLAIN_NUMBER.fullmatch(number):
        return f"original_value '{raw}' is not a plain decimal number"
    value = float(number)
    if not math.isfinite(value):
        return f"original_value '{raw}' is too large to be a finite number"
    return censoring, value


def _localize(naive: datetime, zone: ZoneInfo) -> datetime | None:
    """None when the wall-clock time is ambiguous or doesn't exist in `zone`
    (a daylight-saving transition) - guessing would shift it by an hour."""
    earlier = naive.replace(tzinfo=zone, fold=0)
    later = naive.replace(tzinfo=zone, fold=1)
    if earlier.utcoffset() != later.utcoffset():
        return None
    return earlier


def _parse_timestamp(raw: str, naive_timezone: ZoneInfo | None) -> datetime | str:
    """Returns the UTC timestamp, or an error message."""
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return f"timestamp '{raw}' is not ISO 8601 (expected e.g. 2026-02-01T10:30:00+01:00)"
    if parsed.tzinfo is None:
        if naive_timezone is None:
            return (
                f"timestamp '{raw}' has no UTC offset; add one (e.g. +01:00 or Z) "
                f"or import with an explicit timezone"
            )
        localized = _localize(parsed, naive_timezone)
        if localized is None:
            return f"timestamp '{raw}' falls in a daylight-saving transition in {naive_timezone.key} and is ambiguous"
        parsed = localized
    return parsed.astimezone(timezone.utc)


def parse_cases_csv(
    data: bytes, incident: Incident, naive_timezone: ZoneInfo | None = None
) -> list[HistoricalCase]:
    """Parse the CSV format from PROJECT_CONTEXT.md section 18 into
    HistoricalCase models scoped to `incident`, or raise CaseImportError
    listing every row that can't be imported as-is.

    Accepts comma- or semicolon-delimited files; decimal commas only in the
    latter, where a comma can't be a thousands separator. Timestamps without
    an offset are only accepted when `naive_timezone` says whose wall clock
    they are. The documented column set has no `patient_ref` column, so when
    one isn't present each case's patient_ref falls back to its case_id.
    """
    text = _decode(data)
    if not text.strip():
        raise CaseImportError(["The file is empty"])

    header_line = text.splitlines()[0]
    delimiter = ";" if ";" in header_line and "," not in header_line else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    reader.fieldnames = [name.strip() for name in reader.fieldnames or []]

    missing = [column for column in REQUIRED_COLUMNS if column not in reader.fieldnames]
    if missing:
        raise CaseImportError([f"CSV is missing required columns: {', '.join(missing)}"])

    errors: list[str] = []
    cases: list[HistoricalCase] = []
    first_line_of_case_id: dict[str, int] = {}
    affected_start = incident.affected_start.astimezone(timezone.utc)
    affected_end = incident.affected_end.astimezone(timezone.utc)

    for row in reader:
        line = reader.line_num
        fields = {key: (value or "").strip() for key, value in row.items() if key is not None}
        row_errors: list[str] = []

        case_id = fields["case_id"]
        if case_id == "":
            row_errors.append("case_id is empty")
        elif case_id in first_line_of_case_id:
            row_errors.append(f"case_id '{case_id}' already appears on line {first_line_of_case_id[case_id]}")
        else:
            first_line_of_case_id[case_id] = line

        for column in ("unit", "instrument_id", "historical_output"):
            if fields[column] == "":
                row_errors.append(f"{column} is empty")

        if fields["analyte"].casefold() != incident.analyte.casefold():
            row_errors.append(f"analyte '{fields['analyte']}' does not match the incident's analyte '{incident.analyte}'")

        parsed_value = _parse_value(fields["original_value"], decimal_comma_allowed=delimiter == ";")
        if isinstance(parsed_value, str):
            row_errors.append(parsed_value)

        timestamp = _parse_timestamp(fields["timestamp"], naive_timezone)
        if isinstance(timestamp, str):
            row_errors.append(timestamp)
        elif not affected_start <= timestamp <= affected_end:
            # Quote the value as written: with ?timezone= the UTC form differs
            # from what the user sees in their own file.
            row_errors.append(
                f"timestamp '{fields['timestamp']}' ({timestamp:%Y-%m-%d %H:%M} UTC) is outside the incident's "
                f"affected period ({affected_start:%Y-%m-%d %H:%M} – {affected_end:%Y-%m-%d %H:%M} UTC)"
            )

        if row_errors:
            errors.extend(f"Line {line}: {message}" for message in row_errors)
            continue

        assert isinstance(parsed_value, tuple) and isinstance(timestamp, datetime)
        censoring, value = parsed_value
        cases.append(
            HistoricalCase(
                id=case_id,
                incident_id=incident.id,
                patient_ref=fields.get("patient_ref") or case_id,
                timestamp=timestamp,
                analyte=fields["analyte"],
                original_value=value,
                censoring=censoring,
                unit=fields["unit"],
                instrument_id=fields["instrument_id"],
                method_id=fields.get("method_id") or None,
                historical_rule_id=fields.get("historical_rule_id") or None,
                historical_output=fields["historical_output"],
            )
        )

    if errors:
        raise CaseImportError(errors)
    if not cases:
        raise CaseImportError(["The file has a header but no data rows"])
    return cases
