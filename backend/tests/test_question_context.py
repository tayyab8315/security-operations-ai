from app.workflows.context import remember_question, context_for_rewrite, normalize_question

def test_question_memory_is_bounded_and_excludes_assistant_answers():
    memory = []
    for i in range(20):
        memory = remember_question(memory, str(i), str(i), "database")
    assert len(memory) == 12
    assert memory[-1]["resolved"] == "19"
    assert remember_question(memory, "hello", "hello", "general") == memory
    assert "secret assistant answer" not in context_for_rewrite([], [
        {"role": "user", "text": "count guards"},
        {"role": "assistant", "text": "secret assistant answer"},
    ])

def test_multilingual_normalization_and_malformed_output():
    assert normalize_question(raw="¿Cuántos guardias?", resolved="¿Cuántos guardias?",
                              detected="english",
                              call=lambda *_: '{"query":"How many guards?","language":"es"}') == ("How many guards?", "es")
    assert normalize_question(raw="test", resolved="test", detected="english",
                              call=lambda *_: "not JSON") == ("test", "english")
