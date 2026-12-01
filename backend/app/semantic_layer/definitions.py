"""Business semantic layer (spec §5.4).

Structured business definitions with provenance. Rules:

- CONFIRMED definitions come from the project owner (Faisal, 2026-11-30,
  recorded in docs/business_metadata_draft.md) and always win.
- INFERRED definitions are derived from the actual schema/data only; they
  are marked as such and must never silently override a CONFIRMED item.
- Status vocabularies below are the ACTUAL distinct values found in the
  restored test database (Phase 1 metadata draft, §2-§4).
"""
from __future__ import annotations

CONFIRMED = "CONFIRMED"
INFERRED = "INFERRED"
UNCONFIRMED = "UNCONFIRMED"

# ---------------------------------------------------------------------------
# Business definitions
# ---------------------------------------------------------------------------
DEFINITIONS: list[dict] = [
    {
        "term": "guard",
        "aliases": ["guards", "security guard", "security guards"],
        "definition": "A row in users with role_id = 3 (roles.role_code = 'guard').",
        "sql_hint": "users.role_id = 3",
        "provenance": CONFIRMED,
    },
    {
        "term": "active guard",
        "aliases": ["active guards"],
        "definition": (
            "A guard who is still employed: users.role_id = 3 AND users.status = 1. "
            "users.status states whether the employee is still with the company "
            "(1 = still employed, 0 = has left). employment_status never overrides it."
        ),
        "sql_hint": "users.role_id = 3 AND users.status = 1",
        "provenance": CONFIRMED,
    },
    {
        "term": "employee still employed",
        "aliases": ["active employee", "active employees", "current employees",
                    "employees still working", "staff still employed"],
        "definition": "users.status = 1 (still with the company). status = 0 means the employee has left.",
        "sql_hint": "users.status = 1",
        "provenance": CONFIRMED,
    },
    {
        "term": "employee who has left",
        "aliases": ["former employee", "former employees", "employees who left", "left employees"],
        "definition": "users.status = 0 (has left the company), regardless of employment_status.",
        "sql_hint": "users.status = 0",
        "provenance": CONFIRMED,
    },
    {
        "term": "employment stage",
        "aliases": ["employment status", "probation", "on probation"],
        "definition": (
            "users.employment_status is the current employment STAGE only: "
            "'probation' or 'active' — both mean the person is working. "
            "'probation' counts as employed/working. It never overrides users.status."
        ),
        "sql_hint": "users.employment_status IN ('probation', 'active')",
        "provenance": CONFIRMED,
    },
    {
        "term": "deployed guard",
        "aliases": ["deployed guards", "deployed"],
        "definition": (
            "A guard with a shift_assignments row whose status = 'deployed', "
            "counted only when the guard is still employed (users.status = 1). "
            "An assignment held by an employee who has left (status = 0) does NOT count."
        ),
        "sql_hint": "users.role_id = 3 AND shift_assignments.status = 'deployed' AND users.status = 1 (join on user_id)",
        "provenance": CONFIRMED,
    },
    {
        "term": "open or available shift (business meaning unresolved)",
        "aliases": ["open shifts", "available shifts", "vacant shifts"],
        "definition": (
            "The meaning of a shift being open for a worker to take has not been confirmed. "
            "shifts.status is the active flag; shifts.publish_status is publication state; "
            "shifts.accepting_bids is a separate flag; shifts.required_headcount and the related "
            "assignment records may describe vacancies. These are distinct concepts. "
            "shifts.starts_at and shifts.ends_at may matter when the user specifies a time window. "
            "Do not assume one condition, combine them, or introduce time constraints without an explicit "
            "user definition or approved business rule. Ask which interpretation is intended if it affects the result."
        ),
        "sql_hint": "No confirmed predicate for open shift; ask for clarification unless user explicitly defines it.",
        "provenance": UNCONFIRMED,
    },
    {
        "term": "numeric status rule",
        "aliases": ["status 1", "status 0"],
        "definition": (
            "Across the whole database, numeric status columns use 1 = active / "
            "unblocked (positive state) and 0 = inactive / blocked (negative state)."
        ),
        "sql_hint": "<status column> = 1 for the positive state",
        "provenance": CONFIRMED,
    },
    {
        "term": "active site",
        "aliases": ["open site", "active sites", "open sites"],
        "definition": "sites.status = 'open' (the only value present in the data).",
        "sql_hint": "sites.status = 'open'",
        "provenance": INFERRED,
    },
    {
        "term": "active customer",
        "aliases": ["active customers", "active client", "active clients"],
        "definition": "customers.status = 1 (numeric status rule).",
        "sql_hint": "customers.status = 1",
        "provenance": CONFIRMED,
    },
    {
        "term": "invoice total",
        "aliases": ["total invoiced", "invoice amount", "total invoice amount"],
        "definition": (
            "invoice_runs.total_amount is the invoice total; amount_paid is what "
            "has been paid and payment_status is 'unpaid' for all current rows. "
            "NOTE: invoice_runs.status contains only synthetic placeholder values "
            "(synthetic_01..synthetic_10) in the test data — it has no business "
            "meaning and must not be filtered on as a business status."
        ),
        "sql_hint": "SUM(invoice_runs.total_amount)",
        "provenance": INFERRED,
    },
    {
        "term": "payroll total",
        "aliases": ["total payroll", "net payroll", "total salary", "total salaries"],
        "definition": "payroll_runs.total_net is the net payroll of a run; total_gross is gross.",
        "sql_hint": "SUM(payroll_runs.total_net)",
        "provenance": INFERRED,
    },
    {
        "term": "leave balance",
        "aliases": ["leave balances", "remaining leave", "chhuti balance"],
        "definition": (
            "leave_balances.balance_days per user, leave type (leave_types.code: "
            "annual/sick/unpaid) and year."
        ),
        "sql_hint": "leave_balances joined to leave_types on leave_type_id",
        "provenance": INFERRED,
    },
]

# ---------------------------------------------------------------------------
# Status vocabularies — actual distinct values in the restored test database
# (Phase 1 metadata draft). Values carry the provenance of their column.
# ---------------------------------------------------------------------------
STATUS_VOCABULARIES: dict[str, dict] = {
    "users.status": {"values": [0, 1], "provenance": CONFIRMED,
                     "meaning": "1 = still employed, 0 = has left"},
    "users.employment_status": {"values": ["active", "probation"], "provenance": CONFIRMED,
                                "meaning": "employment stage; both mean working"},
    "customers.status": {"values": [0, 1], "provenance": CONFIRMED, "meaning": "numeric status rule"},
    "shifts.status": {"values": [0, 1], "provenance": CONFIRMED, "meaning": "numeric status rule"},
    "shifts.publish_status": {"values": ["published"], "provenance": INFERRED, "meaning": "publication state"},
    "shift_assignments.status": {"values": ["deployed"], "provenance": CONFIRMED,
                                 "meaning": "'deployed' is the only deployment signal"},
    "sites.status": {"values": ["open"], "provenance": INFERRED, "meaning": "only value present"},
    "attendance_records.status": {"values": ["approved", "closed", "open", "rejected"],
                                  "provenance": INFERRED, "meaning": "attendance record state"},
    "leave_requests.status": {"values": ["approved", "pending", "rejected", "cancelled"],
                              "provenance": INFERRED, "meaning": "leave approval state"},
    "leave_types.status": {"values": [0, 1], "provenance": CONFIRMED, "meaning": "numeric status rule"},
    "invoice_runs.payment_status": {"values": ["unpaid"], "provenance": INFERRED,
                                    "meaning": "only value present"},
    "payroll_runs.status": {"values": ["draft", "finalized", "void"], "provenance": INFERRED,
                            "meaning": "payroll run state"},
    "people_contracts.status": {"values": ["signed", "draft", "void"], "provenance": INFERRED,
                                "meaning": "contract state"},
    "people_documents.status": {"values": ["verified", "uploaded", "pending"], "provenance": INFERRED,
                                "meaning": "document verification state"},
}

# Status columns whose ONLY values in the test data are synthetic placeholders
# (docs/business_metadata_draft.md §4). They carry no business meaning: count
# questions over those tables are fine, but a question that asks to filter by
# a business status on one of these columns cannot be answered reliably and
# must produce a clarification instead of an invented filter.
SYNTHETIC_STATUS_COLUMNS: set[str] = {
    "accounting_connections.status", "accounting_export_jobs.status",
    "compliance_overrides.status", "credit_notes.status", "inbox_messages.status",
    "inbox_threads.status", "invoice_runs.status", "leave_approval_steps.status",
    "patrol_runs.status", "report_jobs.status", "shift_bids.status",
    "shift_swap_approval_steps.status", "shift_swap_requests.status",
    "site_documents.status", "site_incidents.status", "sos_incidents.status",
}

SYNTHETIC_STATUS_TABLES: set[str] = {c.split(".")[0] for c in SYNTHETIC_STATUS_COLUMNS}

# ---------------------------------------------------------------------------
# Synonyms for deterministic schema linking (English + Roman Urdu).
# Maps a question term to the business tables it most likely refers to.
# ---------------------------------------------------------------------------
TERM_TABLE_SYNONYMS: dict[str, list[str]] = {
    "guard": ["users", "shift_assignments"],
    "guards": ["users", "shift_assignments"],
    "employee": ["users"],
    "employees": ["users"],
    "staff": ["users"],
    "mulazim": ["users"],
    "mulazimeen": ["users"],
    "worker": ["users"],
    "supervisor": ["users"],
    "deployed": ["shift_assignments", "users"],
    "deployment": ["shift_assignments"],
    "shift": ["shifts", "shift_assignments"],
    "shifts": ["shifts", "shift_assignments"],
    "site": ["sites"],
    "sites": ["sites"],
    "customer": ["customers", "sites"],
    "customers": ["customers", "sites"],
    "client": ["customers"],
    "clients": ["customers"],
    "attendance": ["attendance_records"],
    "hazri": ["attendance_records"],
    "present": ["attendance_records"],
    "leave": ["leave_requests", "leave_balances", "leave_types"],
    "chhuti": ["leave_requests", "leave_balances", "leave_types"],
    "vacation": ["leave_requests", "leave_balances"],
    "invoice": ["invoice_runs", "invoice_lines"],
    "invoices": ["invoice_runs", "invoice_lines"],
    "billing": ["invoice_runs", "invoice_lines"],
    "payment": ["invoice_payments", "invoice_runs"],
    "payments": ["invoice_payments", "invoice_runs"],
    "payroll": ["payroll_runs", "payroll_lines"],
    "salary": ["payroll_runs", "payroll_lines"],
    "salaries": ["payroll_runs", "payroll_lines"],
    "tankhwah": ["payroll_runs", "payroll_lines"],
    "patrol": ["patrol_assignments", "patrol_runs", "patrol_checkpoints"],
    "incident": ["site_incidents", "sos_incidents"],
    "incidents": ["site_incidents", "sos_incidents"],
    "contract": ["people_contracts"],
    "contracts": ["people_contracts"],
    "document": ["people_documents", "site_documents"],
    "documents": ["people_documents", "site_documents"],
    "vehicle": ["fleet_vehicles"],
    "vehicles": ["fleet_vehicles"],
    "asset": ["assets"],
    "assets": ["assets"],
    "visitor": ["visitor_logs", "visitor_pre_registrations"],
    "visitors": ["visitor_logs", "visitor_pre_registrations"],
    "vendor": ["vendors"],
    "vendors": ["vendors"],
    "role": ["roles"],
    "roles": ["roles"],
    "probation": ["users"],
}


def definitions_for_terms(terms: list[str]) -> list[dict]:
    """Definitions whose term/aliases overlap the given question terms."""
    lowered = [t.lower() for t in terms]
    out = []
    for d in DEFINITIONS:
        keys = [d["term"], *d.get("aliases", [])]
        if any(k.lower() in lowered or any(k.lower() in t for t in lowered) for k in keys):
            out.append(d)
    return out


def relevant_definitions(question: str) -> list[dict]:
    """Definitions relevant to a free-text question (substring match)."""
    q = question.lower()
    out = []
    for d in DEFINITIONS:
        keys = [d["term"], *d.get("aliases", [])]
        if any(k.lower() in q for k in keys):
            out.append(d)
    return out
