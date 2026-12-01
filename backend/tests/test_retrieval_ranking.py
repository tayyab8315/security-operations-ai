from app.rag.ranking import merge_candidates, rerank

def test_merge_preserves_identity_and_best_scores():
    a = {"point_id": "1", "dense_score": .3, "rrf_score": .02}
    b = {"point_id": "1", "dense_score": .6, "rrf_score": .01}
    c = {"point_id": "2", "dense_score": .4}
    merged = merge_candidates([a], [b, c])
    assert len(merged) == 2
    assert merged[0]["dense_score"] == .6
    assert merged[0]["rrf_score"] == .02
    assert a["dense_score"] == .3

def test_rerank_prefers_relevant_passage_and_respects_limit():
    candidates = [
        {"point_id": "a", "text": "parking access", "dense_score": .3, "rrf_score": .01},
        {"point_id": "b", "text": "annual leave entitlement", "dense_score": .7, "rrf_score": .03}
    ]
    result = rerank("annual leave entitlement", candidates, 1)
    assert [r["point_id"] for r in result] == ["b"]
    assert "rerank_score" in result[0]
