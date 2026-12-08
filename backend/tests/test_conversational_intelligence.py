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


def test_nonliteral_social_label_does_not_override_actual_question():
    w = ChatWorkflow.__new__(ChatWorkflow)
    w.settings = SimpleNamespace(adaptive_execution_enabled=True)
    w._llm_calls = 0
    w._llm_text = lambda **kw: "Main company records aur policies ke baray mein madad kar sakta hun."
    w.gateway = SimpleNamespace(chat=lambda **kw: {"choices":[{"message":{"content":'{"accepted":true}'}}]})
    result = w.node_general({"route":"general","social_act":"acknowledgement",
        "detected_language":"roman_urdu","raw_question":"tm meri madad kesy kr skty ho?"})
    assert "company records" in result["final_answer"]
    assert result["verification"]["response_strategy"]=="question_aware_conversation"


def test_rejected_social_draft_does_not_return_unchecked_acknowledgement():
    w = ChatWorkflow.__new__(ChatWorkflow)
    w.settings = SimpleNamespace(adaptive_execution_enabled=True)
    w._llm_calls = 0
    w._llm_text = lambda **kw: "Theek hai."
    w.gateway = SimpleNamespace(chat=lambda **kw: {"choices":[{"message":{"content":'{"accepted":false}'}}]})
    result = w.node_general({"route":"general","social_act":"acknowledgement",
        "detected_language":"roman_urdu","raw_question":"tm meri madad kesy kr skty ho?"})
    assert result["final_answer"] != "Theek hai."
