"""Phase 4 spreadsheet analysis tests (§7): structured ops only, values
checked against independently computed pandas results in the test itself."""
from __future__ import annotations

import io
import json
from pathlib import Path

import pandas as pd
import pytest

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "phase4"


@pytest.fixture(scope="module")
def admin_token(client, admin_credentials):
    resp = client.post("/api/auth/login", json={
        "email": admin_credentials["email"], "password": admin_credentials["password"]})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _run(client, token, path: Path, op: dict):
    with open(path, "rb") as fh:
        resp = client.post("/api/analysis/spreadsheet", headers=_auth(token),
                           files={"file": (path.name, fh)},
                           data={"operation": json.dumps(op)})
    assert resp.status_code == 200, resp.text
    return resp.json()


def _expected_frame() -> pd.DataFrame:
    return pd.read_csv(FIXTURES / "attendance_fixture.csv")


def test_group_aggregate_matches_pandas(client, admin_token):
    body = _run(client, admin_token, FIXTURES / "attendance_fixture.xlsx", {
        "sheet": "Attendance", "operation": "group_aggregate",
        "group_by": ["guard_name"],
        "aggregations": [{"column": "hours", "fn": "sum", "alias": "total_hours"}],
        "sort_by": "guard_name", "ascending": True})
    expected = (_expected_frame().groupby("guard_name")["hours"].sum()
                .reset_index().sort_values("guard_name"))
    got = {r["guard_name"]: r["total_hours"] for r in body["rows"]}
    for _, row in expected.iterrows():
        assert got[row["guard_name"]] == pytest.approx(row["hours"])
    assert body["source_rows"] == 12


def test_filter_matches_pandas(client, admin_token):
    body = _run(client, admin_token, FIXTURES / "attendance_fixture.csv", {
        "operation": "filter",
        "filters": [{"column": "status", "op": "eq", "value": "late"}]})
    expected = _expected_frame()
    expected = expected[expected["status"] == "late"]
    assert body["filtered_rows"] == len(expected) == 2
    assert {r["guard_name"] for r in body["rows"]} == set(expected["guard_name"])


def test_describe_distinguishes_blank_from_zero(client, admin_token):
    body = _run(client, admin_token, FIXTURES / "attendance_fixture.csv", {
        "operation": "describe"})
    hours = body["describe"]["hours"]
    expected = _expected_frame()["hours"]
    assert hours["null_count"] == int(expected.isna().sum()) == 1
    assert hours["zeros"] == int((expected == 0).sum()) == 1
    assert hours["sum"] == pytest.approx(float(expected.sum()))


def test_pivot_matches_pandas(client, admin_token):
    body = _run(client, admin_token, FIXTURES / "attendance_fixture.xlsx", {
        "sheet": "Attendance", "operation": "pivot",
        "group_by": ["site"], "pivot_column": "status",
        "aggregations": [{"column": "hours", "fn": "sum"}]})
    expected = pd.pivot_table(_expected_frame(), index="site", columns="status",
                              values="hours", aggfunc="sum", fill_value=0)
    got = {r["site"]: r for r in body["rows"]}
    for site in expected.index:
        for status in expected.columns:
            assert got[site][status] == pytest.approx(float(expected.loc[site, status]))


def test_unknown_column_rejected(client, admin_token):
    with open(FIXTURES / "attendance_fixture.csv", "rb") as fh:
        resp = client.post("/api/analysis/spreadsheet", headers=_auth(admin_token),
                           files={"file": ("attendance_fixture.csv", fh)},
                           data={"operation": json.dumps({
                               "operation": "filter",
                               "filters": [{"column": "nope", "op": "eq", "value": 1}]})})
    assert resp.status_code == 400, resp.text


def test_analysis_requires_jwt(client):
    with open(FIXTURES / "attendance_fixture.csv", "rb") as fh:
        resp = client.post("/api/analysis/spreadsheet",
                           files={"file": ("attendance_fixture.csv", fh)},
                           data={"operation": json.dumps({"operation": "describe"})})
    assert resp.status_code in (401, 403), resp.text
