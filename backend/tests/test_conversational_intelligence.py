from types import SimpleNamespace
from app.workflows.graph import ChatWorkflow, get_workflow


def test_conversation_rejects_invented_capability():
    w = ChatWorkflow.__new__(ChatWorkflow)
    w._llm_calls = 0
    w._llm_text = lambda **kw: "I can browse the internet and send emails."
    w.gateway = SimpleNamespace(chat=lambda **kw: {"choices": [{"message": {"content": '{"accepted": false}'}}]})
    answer = w.node_general({"route": "general", "social_act": "capabilities", "detected_language": "english",
                             "raw_question": "What can you do?"})["final_answer"]
    assert "browse the internet" not in answer


def test_request_workflows_are_distinct(monkeypatch):
    from app.workflows import graph
    monkeypatch.setattr(graph, "ChatWorkflow", lambda: object())
    assert get_workflow() is not get_workflow()
