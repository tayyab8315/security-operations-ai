"""Offline workflow checks for successful admin SQL disclosure."""
from app.database.models import Role
from app.text_to_sql.engine import QueryOutcome
from app.workflows.graph import ChatWorkflow


def test_sql_visible_only_for_successful_verified_admin():
    class Engine:
        def __init__(self):
            self.outcome = QueryOutcome(status="ok", question="count",
                                        sql="SELECT COUNT(*) FROM users",
                                        verification={"verified": True})

        def ask(self, *args, **kwargs):
            return self.outcome

    # Do not initialize any provider or database.
    workflow = ChatWorkflow.__new__(ChatWorkflow)
    workflow.engine = Engine()
    state = {"role": Role.admin.value}
    assert workflow._run_database(state, "count")["sql"] == "SELECT COUNT(*) FROM users"
    for role in (Role.guard, Role.dispatcher, Role.client):
        assert workflow._run_database({"role": role.value}, "count")["sql"] is None
    for status in ("error", "denied", "clarification"):
        workflow.engine.outcome.status = status
        assert workflow._run_database(state, "count")["sql"] is None
    workflow.engine.outcome.status = "ok"
    workflow.engine.outcome.verification = {"verified": False}
    assert workflow._run_database(state, "count")["sql"] is None
