"""LIVE held-out evaluation of the Text-to-SQL engine (spec §17).

Each case computes ground truth with its OWN hand-written reference SQL
against a_ashfaque_dev and compares result VALUES (never SQL strings)
with the engine's executed result. These questions are held out: none of
them appears in the verified-examples registry.

This suite makes real OpenRouter calls (free tier) — one generation per
question plus bounded self-correction. Results are written to
docs/phase3_eval_results.json for the Phase 3 report.
"""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import text

from app.database.business import get_business_engine
from app.database.models import Role
from app.text_to_sql.engine import TextToSQLEngine

PROJECT_ROOT = Path(__file__).resolve().parents[2]
RESULTS_FILE = PROJECT_ROOT / "docs" / "phase3_eval_results.json"

# (id, question, reference_sql, compare_mode)
CASES = [
    ("q01_active_guards", "How many active guards are there?",
     "SELECT COUNT(*) FROM users WHERE role_id = 3 AND status = 1", "scalar"),
    ("q02_deployed_guards", "How many guards are currently deployed?",
     "SELECT COUNT(DISTINCT sa.user_id) FROM shift_assignments sa "
     "JOIN users u ON u.user_id = sa.user_id WHERE sa.status = 'deployed' AND u.status = 1",
     "scalar"),
    ("q03_ru_guard_one_annual_leave", "Guard One ki annual leave balance kitni hai?",
     "SELECT lb.balance_days FROM leave_balances lb "
     "JOIN leave_types lt ON lt.leave_type_id = lb.leave_type_id "
     "JOIN users u ON u.user_id = lb.user_id "
     "WHERE u.name = 'Guard One' AND lt.code = 'annual' AND lb.year = 2026", "scalar"),
    ("q04_sites_list", "List all sites and their status",
     "SELECT name, status FROM sites ORDER BY site_id", "rows"),
    ("q05_invoice_total", "What is the total amount of all invoices?",
     "SELECT SUM(total_amount) FROM invoice_runs", "scalar"),
    ("q06_customer_of_site", "Which customer does the site Harbor Mall Main Entrance belong to?",
     "SELECT c.name FROM sites s JOIN customers c ON c.customer_id = s.customer_id "
     "WHERE s.name = 'Harbor Mall Main Entrance'", "scalar"),
    ("q07_attendance_october", "How many attendance records were recorded in October 2026?",
     "SELECT COUNT(*) FROM attendance_records "
     "WHERE work_date BETWEEN '2026-10-01' AND '2026-10-31'", "scalar"),
    ("q08_ru_employees_working", "Company mein abhi kul kitne mulazimeen kaam kar rahe hain?",
     "SELECT COUNT(*) FROM users WHERE status = 1", "scalar"),
    ("q09_pending_leave", "How many leave requests are pending?",
     "SELECT COUNT(*) FROM leave_requests WHERE status = 'pending'", "scalar"),
    ("q10_guard_one_attendance", "How many attendance records does Guard One have?",
     "SELECT COUNT(*) FROM attendance_records a JOIN users u ON u.user_id = a.user_id "
     "WHERE u.name = 'Guard One'", "scalar"),
    ("q11_payroll_net_total", "What is the total net payroll amount?",
     "SELECT SUM(total_net) FROM payroll_runs", "scalar"),
    ("q12_customer_names", "List the names of all customers",
     "SELECT name FROM customers ORDER BY customer_id", "rows"),
    ("q13_ru_harbor_shift", "Harbor Mall Main Entrance site par kaunsi shift hai?",
     "SELECT name FROM shifts WHERE site_id = 2", "scalar"),
    ("q14_probation_count", "How many employees are on probation?",
     "SELECT COUNT(*) FROM users WHERE employment_status = 'probation'", "scalar"),
    ("q15_approved_attendance", "How many attendance records are approved?",
     "SELECT COUNT(*) FROM attendance_records WHERE status = 'approved'", "scalar"),
]

_results: list[dict] = []


def _norm(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        return value.strip()
    return value


def _ref_rows(sql: str) -> list[tuple]:
    engine = get_business_engine()
    with engine.connect() as conn:
        rows = conn.execute(text(sql)).fetchall()
    return [tuple(_norm(v) for v in row) for row in rows]


def _engine_rows(outcome) -> list[tuple]:
    return [tuple(_norm(v) for v in row.values()) for row in outcome.rows]


def _matches(mode: str, ref: list[tuple], got: list[tuple]) -> bool:
    if mode == "scalar":
        return len(ref) == 1 and len(got) >= 1 and any(ref[0][0] == g[0] or ref[0] == g for g in got) and len(got) == 1
    # rows: same count, and every reference row's values appear together
    # in some engine row (engine may add harmless extra columns).
    if len(ref) != len(got):
        return False
    remaining = list(got)
    for ref_row in ref:
        hit = None
        for got_row in remaining:
            if set(ref_row) <= set(got_row):
                hit = got_row
                break
        if hit is None:
            return False
        remaining.remove(hit)
    return True


@pytest.fixture(scope="module")
def engine() -> TextToSQLEngine:
    return TextToSQLEngine()


@pytest.mark.parametrize("case_id,question,ref_sql,mode", CASES, ids=[c[0] for c in CASES])
def test_eval_case(engine, case_id, question, ref_sql, mode):
    ref = _ref_rows(ref_sql)
    outcome = engine.ask(question, role=Role.admin)
    got = _engine_rows(outcome) if outcome.status == "ok" else []
    passed = outcome.status == "ok" and _matches(mode, ref, got)
    _results.append(
        {
            "id": case_id,
            "question": question,
            "reference_sql": ref_sql,
            "expected": [list(r) for r in ref],
            "engine_status": outcome.status,
            "engine_sql": outcome.sql,
            "engine_rows": [list(r) for r in got],
            "engine_error": outcome.error,
            "attempts": outcome.attempts,
            "llm_calls": outcome.usage.get("llm_calls"),
            "passed": passed,
        }
    )
    assert passed, (
        f"{case_id}: status={outcome.status} error={outcome.error} "
        f"sql={outcome.sql} expected={ref} got={got}"
    )


def test_zzz_write_results():
    RESULTS_FILE.write_text(json.dumps(_results, indent=2, default=str), encoding="utf-8")
    assert RESULTS_FILE.exists()
