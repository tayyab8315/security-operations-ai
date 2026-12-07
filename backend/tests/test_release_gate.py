from app.evaluation.release_gate import assess,sql_hash
import pytest

def fixture():
    manifest=[{"id":str(i),"question":f"Question {i}"} for i in range(100)]
    actual={"cases":[{**c,"attempts":[{"id":c["id"],"status":"passed","generated_sql":"SELECT COUNT(*) FROM machines",
        "route":"database","verification":{"db_status":"ok"},"query_details":{"verified":True}}]} for c in manifest]}
    reviews={c["id"]:{"sql_sha256":sql_hash("SELECT COUNT(*) FROM machines"),"semantic_correct":True,"reviewer":"fixture reviewer"} for c in manifest}
    return manifest,actual,reviews

def test_gate_does_not_confuse_result_match_with_semantic_review():
    m,a,r=fixture()
    assert assess(m,a,r)["benchmark_gate_passed"]
    assert not assess(m,a,r)["production_approved"]
    r.pop("0");r.pop("1")
    assert assess(m,a,r)["full_suite_first_attempt_semantic_accuracy"]==98
    assert not assess(m,a,r)["benchmark_gate_passed"]

def test_incomplete_and_retry_cannot_inflate_gate():
    m,a,r=fixture()
    a["cases"][0]["attempts"].insert(0,{"id":"0","status":"failed"})
    a["cases"][1]["attempts"]=[]
    x=assess(m,a,r)
    assert x["result_passed"]==98 and not x["benchmark_gate_passed"]
    a["cases"][2]["question"]="Modified"
    with pytest.raises(ValueError):
        assess(m,a,r)


def test_reference_binding_is_required_for_real_manifests():
    m,a,r=fixture()
    for c in m:
        c["reference_sql"]="SELECT COUNT(*) FROM machines"
    assert not assess(m,a,r)["benchmark_gate_passed"]
    for c in a["cases"]:
        c["reference_sha256"]=sql_hash("SELECT COUNT(*) FROM machines")
    assert assess(m,a,r)["benchmark_gate_passed"]
    a["cases"][0]["attempts"][0]["reference_sql"]="SELECT COUNT(*) FROM different_table"
    with pytest.raises(ValueError):
        assess(m,a,r)
