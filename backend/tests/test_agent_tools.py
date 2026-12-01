"""Offline tests for the bounded agent tools and citation validator."""
import json
from app.workflows.agent_tools import run_hybrid_tools, check_draft


def _call_item(name, args, n=1):
    return {"id": str(n), "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}


def test_hybrid_tool_use_and_unknown_tool_rejection():
    seen = []
    def call(messages, tools):
        return {"choices": [{"message": {"tool_calls": [
            _call_item("unknown", {"question": "test"}, 1),
            _call_item("query_database", {"question": "count guards"}, 2),
            _call_item("search_documents", {"question": "guard policy"}, 3),
        ]}}]}
    def db(q):
        seen.append(("db", q))
        return {"status": "ok", "rows": [{"count": 1}]}
    def doc(q):
        seen.append(("doc", q))
        return {"status": "evidence"}
    _, _, trace = run_hybrid_tools(question="both", db_question="db", doc_question="doc",
                                  call=call, database=db, documents=doc)
    assert seen == [("db", "count guards"), ("doc", "guard policy")]
    assert len(trace) == 2


def test_tool_fallback_and_denial_is_not_retried():
    count = []
    def db(q):
        count.append(q)
        return {"status": "denied"}
    def call(messages, tools):
        return {"choices": [{"message": {"tool_calls": [
            _call_item("query_database", {"question": "count guards"}),
        ]}}]}
    _, doc, trace = run_hybrid_tools(question="both", db_question="db", doc_question="doc",
                                    call=call, database=db, documents=lambda q: {"status": "evidence"})
    assert count == ["count guards"]
    assert doc["status"] == "evidence"
    assert trace[-1]["fallback"] is True


def test_citation_markers_are_not_numeric_claims():
    import re
    numbers = lambda s: set(re.findall(r"\d+", s))
    assert check_draft("14 days [1]", {"14"}, 1, numbers) is None
    assert check_draft("15 days [1]", {"14"}, 1, numbers)
    assert check_draft("14 days [9]", {"14"}, 1, numbers)
    assert check_draft("14 days", {"14"}, 1, numbers)
