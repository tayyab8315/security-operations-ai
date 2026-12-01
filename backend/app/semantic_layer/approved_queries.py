"""Exact reviewed business-intent templates; no user SQL interpolation."""
from __future__ import annotations
import re
from dataclasses import dataclass
from app.text_to_sql.plan import PlanAndSQL, QueryPlan


@dataclass(frozen=True)
class ApprovedQuery:
    key: str
    questions: tuple[str, ...]
    sql: str
    tables: tuple[str, ...]
    columns: tuple[str, ...]
    intent: str = "list"


QUERIES = (
    ApprovedQuery("active_guards",
        ("how many active guards are there", "how many active guards", "count active guards"),
        "SELECT COUNT(*) AS active_guards FROM users WHERE role_id = 3 AND status = 1",
        ("users",), ("active_guards",), "count"),
    ApprovedQuery("unassigned_shifts",
        ("mjhy wh sari shifts dikhao jo abhi tak kisi guard ko assign nhi hui",
         "show all shifts that have not been assigned to any guard", "show all shifts with no guard assignments"),
        "SELECT s.name AS shift_name, s.shift_code AS shift_code FROM shifts s "
        "WHERE NOT EXISTS (SELECT 1 FROM shift_assignments sa "
        "JOIN users u ON u.user_id = sa.user_id WHERE sa.shift_id = s.shift_id AND u.role_id = 3)",
        ("shifts", "shift_assignments", "users"), ("shift_name", "shift_code")),
    ApprovedQuery("all_guard_assignments",
        ("show all guards with their assigned shift names site names and customer names",
         "show all guards with their shifts sites and customers"),
        "SELECT u.name AS guard_name, sh.name AS shift_name, s.name AS site_name, "
        "c.name AS customer_name FROM users u "
        "LEFT JOIN shift_assignments sa ON u.user_id = sa.user_id "
        "LEFT JOIN shifts sh ON sa.shift_id = sh.shift_id "
        "LEFT JOIN sites s ON sh.site_id = s.site_id "
        "LEFT JOIN customers c ON s.customer_id = c.customer_id WHERE u.role_id = 3",
        ("users", "shift_assignments", "shifts", "sites", "customers"),
        ("guard_name", "shift_name", "site_name", "customer_name")),
    ApprovedQuery("all_customer_deployments",
        ("show all customers with their sites shifts and deployed guards",),
        "SELECT c.name AS customer_name, s.name AS site_name, sh.name AS shift_name, "
        "g.guard_name AS guard_name FROM customers c "
        "LEFT JOIN sites s ON c.customer_id = s.customer_id "
        "LEFT JOIN shifts sh ON s.site_id = sh.site_id "
        "LEFT JOIN (SELECT sa.shift_id, u.name AS guard_name FROM shift_assignments sa "
        "JOIN users u ON sa.user_id = u.user_id "
        "WHERE sa.status = 'deployed' AND u.status = 1 AND u.role_id = 3) g "
        "ON sh.shift_id = g.shift_id",
        ("customers", "sites", "shifts", "shift_assignments", "users"),
        ("customer_name", "site_name", "shift_name", "guard_name")),
    ApprovedQuery("deployed_guard_count",
        ("how many guards are currently deployed", "how many deployed guards are there", "count deployed guards"),
        "SELECT COUNT(DISTINCT u.user_id) AS deployed_guards FROM users u "
        "JOIN shift_assignments sa ON sa.user_id = u.user_id "
        "WHERE u.role_id = 3 AND u.status = 1 AND sa.status = 'deployed'",
        ("users", "shift_assignments"), ("deployed_guards",), "count"),
)
_BY_QUESTION = {q: item for item in QUERIES for q in item.questions}


def find_approved(question: str) -> ApprovedQuery | None:
    return _BY_QUESTION.get(" ".join(re.findall(r"[^\W]+", question.casefold())))


def as_plan(item: ApprovedQuery) -> PlanAndSQL:
    return PlanAndSQL(plan=QueryPlan(intent=item.intent, tables=list(item.tables),
                                   expected_columns=list(item.columns)), sql=item.sql)


# Separate reference formulations for three approved metrics. These compare
# results, not SQL strings. They are independently validated before execution.
REFERENCE_SQL = {
    "active_guards": "SELECT COALESCE(SUM(CASE WHEN role_id = 3 AND status = 1 THEN 1 ELSE 0 END), 0) AS active_guards FROM users",
    "deployed_guard_count": "SELECT COUNT(*) AS deployed_guards FROM users u "
        "WHERE u.role_id = 3 AND u.status = 1 AND EXISTS "
        "(SELECT 1 FROM shift_assignments sa WHERE sa.user_id = u.user_id AND sa.status = 'deployed')",
    "unassigned_shifts": "SELECT s.name AS shift_name, s.shift_code AS shift_code FROM shifts s "
        "WHERE s.shift_id NOT IN (SELECT sa.shift_id FROM shift_assignments sa "
        "JOIN users u ON u.user_id = sa.user_id WHERE u.role_id = 3 AND sa.shift_id IS NOT NULL)",
}
