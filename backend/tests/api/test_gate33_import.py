"""Gate 33: real-world LIS export shapes at the import boundary.

Each test is one probe from docs/GATE_33_REPORT.md. Three of them produced a
wrong verdict with no warning before this gate (unitless rule, foreign
analyte, case outside the affected period); the rest crashed the import
with a bare 500 or silently reinterpreted the data.
"""

import io

from tests.api.test_incidents_api import INCIDENT_PAYLOAD
from tests.api.test_rules_api import RULE_PAYLOAD

HEADER = "case_id,timestamp,analyte,original_value,unit,instrument_id,method_id,historical_rule_id,historical_output\n"


def _row(case_id="A", timestamp="2026-01-10T10:10:00Z", value="5.2", unit="mmol/L", output="HIGH", analyte="K") -> str:
    return f"{case_id},{timestamp},{analyte},{value},{unit},ANALYZER-7,M1,RULE-K-V3,{output}\n"


def _setup(client, incident=None, rule=None):
    client.post("/api/incidents", json=incident or INCIDENT_PAYLOAD)
    client.post("/api/rules", json=rule or RULE_PAYLOAD)


def _import(client, data: bytes, **params):
    return client.post(
        "/api/incidents/INC-K-001/cases/import",
        params=params,
        files={"file": ("cases.csv", io.BytesIO(data), "text/csv")},
    )


def _import_rows(client, *rows: str, **params):
    return _import(client, (HEADER + "".join(rows)).encode(), **params)


def _errors(response) -> list[str]:
    return response.json()["detail"]["errors"]


def _case_count(client) -> int:
    return len(client.get("/api/incidents/INC-K-001/cases").json())


# --- Wrong verdicts that used to pass silently ------------------------------


def test_mg_per_dl_case_against_a_unitless_rule_is_not_given_a_verdict(client):
    rule = {key: value for key, value in RULE_PAYLOAD.items() if key != "unit"}
    _setup(client, rule=rule)
    _import_rows(client, _row(value="20.3", unit="mg/dL", output="CRITICAL"))

    result = client.post("/api/incidents/INC-K-001/analyze").json()[0]

    assert result["status"] == "NON_REPLAYABLE"
    assert "no documented unit" in result["reason"]


def test_a_foreign_analyte_is_rejected(client):
    _setup(client)

    response = _import_rows(client, _row(analyte="Na"))

    assert response.status_code == 422
    assert _errors(response) == ["Line 2: analyte 'Na' does not match the incident's analyte 'K'"]


def test_analyte_match_ignores_case(client):
    _setup(client)

    assert _import_rows(client, _row(analyte="k")).status_code == 201


def test_a_case_outside_the_affected_period_is_rejected(client):
    _setup(client)

    response = _import_rows(client, _row(timestamp="2026-03-01T10:00:00Z"))

    assert response.status_code == 422
    assert "outside the incident's affected period" in _errors(response)[0]


# --- Timestamps ---------------------------------------------------------------


def test_a_timestamp_without_offset_is_rejected_by_default(client):
    _setup(client)

    response = _import_rows(client, _row(timestamp="2026-01-10 10:10"))

    assert response.status_code == 422
    assert "has no UTC offset" in _errors(response)[0]


def test_a_timestamp_without_offset_is_read_in_the_given_timezone(client):
    _setup(client)

    response = _import_rows(client, _row(timestamp="2026-01-10 10:10"), timezone="Europe/Stockholm")

    assert response.status_code == 201
    assert response.json()[0]["timestamp"] == "2026-01-10T09:10:00Z"


def test_an_explicit_offset_wins_over_the_given_timezone(client):
    _setup(client)

    response = _import_rows(client, _row(timestamp="2026-01-10T10:10:00Z"), timezone="Europe/Stockholm")

    assert response.json()[0]["timestamp"] == "2026-01-10T10:10:00Z"


def test_wall_clock_times_inside_a_dst_transition_are_rejected(client):
    incident = {**INCIDENT_PAYLOAD, "affected_start": "2026-03-01T00:00:00Z", "affected_end": "2026-11-01T00:00:00Z"}
    _setup(client, incident=incident)

    response = _import_rows(
        client,
        _row(case_id="SPRING", timestamp="2026-03-29 02:30"),  # skipped: clocks jump 02:00 -> 03:00
        _row(case_id="AUTUMN", timestamp="2026-10-25 02:30"),  # occurs twice: 03:00 -> 02:00
        timezone="Europe/Stockholm",
    )

    assert response.status_code == 422
    assert len(_errors(response)) == 2
    assert all("daylight-saving transition" in error for error in _errors(response))


def test_an_unknown_timezone_is_rejected(client):
    _setup(client)

    response = _import_rows(client, _row(), timezone="Europe/Atlantis")

    assert response.status_code == 422
    assert _errors(response) == ["Unknown timezone 'Europe/Atlantis'"]


def test_a_day_first_date_is_rejected_rather_than_guessed(client):
    _setup(client)

    response = _import_rows(client, _row(timestamp="10/01/2026 10:10"))

    assert response.status_code == 422
    assert "is not ISO 8601" in _errors(response)[0]


# --- Values ---------------------------------------------------------------------


def test_censored_values_are_imported_and_sent_to_manual_review(client):
    _setup(client)

    response = _import_rows(client, _row(case_id="LO", value="<2.0", output="LOW"), _row(case_id="HI", value=">10", output="CRITICAL"))

    assert response.status_code == 201
    assert [(case["censoring"], case["original_value"]) for case in response.json()] == [("<", 2.0), (">", 10.0)]
    results = client.post("/api/incidents/INC-K-001/analyze").json()
    assert {result["status"] for result in results} == {"NON_REPLAYABLE"}
    assert all("censored" in result["reason"] for result in results)


def test_non_numeric_values_are_rejected(client):
    _setup(client)

    response = _import_rows(
        client,
        _row(case_id="NAN", value="NaN"),
        _row(case_id="INF", value="inf"),
        _row(case_id="EMPTY", value=""),
        _row(case_id="NA", value="n/a"),
    )

    assert response.status_code == 422
    assert len(_errors(response)) == 4


def test_a_decimal_comma_in_a_comma_delimited_file_is_rejected(client):
    # "5,2" could just as well be a thousands-separated 52 in a comma file.
    _setup(client)

    response = _import_rows(client, _row(value='"5,2"'))

    assert response.status_code == 422
    assert "is not a plain decimal number" in _errors(response)[0]


def test_a_semicolon_delimited_file_with_decimal_commas_is_accepted(client):
    _setup(client)
    data = (HEADER.replace(",", ";") + _row().replace(",", ";").replace("5.2", "5,2")).encode()

    response = _import(client, data)

    assert response.status_code == 201
    assert response.json()[0]["original_value"] == 5.2


# --- Encoding and layout -----------------------------------------------------------


def test_a_utf8_bom_and_crlf_line_endings_are_accepted(client):
    _setup(client)
    data = ("﻿" + HEADER + _row()).replace("\n", "\r\n").encode()

    assert _import(client, data).status_code == 201


def test_a_cp1252_encoded_file_is_accepted(client):
    _setup(client)

    response = _import(client, (HEADER + _row(case_id="Å1")).encode("cp1252"))

    assert response.status_code == 201
    assert response.json()[0]["id"] == "Å1"


def test_surrounding_whitespace_is_not_mistaken_for_an_override(client):
    _setup(client)
    _import_rows(client, _row(value=" 5.2 ", output="HIGH "))

    result = client.post("/api/incidents/INC-K-001/analyze").json()[0]

    assert result["status"] == "MATERIAL"


def test_empty_and_header_only_files_are_rejected(client):
    _setup(client)

    assert _errors(_import(client, b"")) == ["The file is empty"]
    assert _errors(_import(client, HEADER.encode())) == ["The file has a header but no data rows"]


# --- Identity and atomicity ---------------------------------------------------------


def test_a_duplicate_case_id_within_the_file_is_rejected(client):
    _setup(client)

    response = _import_rows(client, _row(), _row(value="6.4", output="CRITICAL"))

    assert response.status_code == 422
    assert _errors(response) == ["Line 3: case_id 'A' already appears on line 2"]


def test_reimporting_existing_case_ids_is_a_conflict_not_a_crash(client):
    _setup(client)
    _import_rows(client, _row())

    response = _import_rows(client, _row())

    assert response.status_code == 409
    assert _errors(response) == ["case_id 'A' already exists in this incident"]


def test_one_bad_row_means_nothing_is_imported_and_every_problem_is_listed(client):
    _setup(client)

    response = _import_rows(
        client,
        _row(case_id="GOOD"),
        _row(case_id="BAD1", value="NaN"),
        _row(case_id="BAD2", timestamp="2026-01-10 10:10"),
    )

    assert response.status_code == 422
    assert [error.split(":")[0] for error in _errors(response)] == ["Line 3", "Line 4"]
    assert _case_count(client) == 0

