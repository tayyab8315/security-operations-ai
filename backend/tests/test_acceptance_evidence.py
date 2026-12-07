import copy
import pytest
from app.evaluation.compare_runs import compare,reference_hash
from app.evaluation.readiness import settings_checks
from app.core.config import Settings


def sample():
    sql="SELECT COUNT(*) FROM widgets"
    return {"cases":[{"id":"a","category":"counts","question":"Count widgets",
        "reference_sha256":reference_hash(sql),"attempts":[{"id":"a","status":"passed",
        "reference_sql":sql,"generated_sql":sql,"route":"database",
        "verification":{"db_status":"ok"},"query_details":{"verified":True},"elapsed_ms":20}]}]}


def test_comparison_binds_references_and_uses_first_attempt_only():
    a=sample()
    b=copy.deepcopy(a)
    b["cases"][0]["attempts"].insert(0,{"id":"a","status":"failed","elapsed_ms":30})
    r=compare(a,b)
    assert r["reference_manifest_verified"] and r["accuracy_change_percentage_points"]==-100
    assert r["after"]["median_ms"]==30 and not r["production_approved"]
    b["cases"][0]["reference_sha256"]=reference_hash("SELECT 1")
    with pytest.raises(ValueError):
        compare(a,b)


def test_legacy_report_cannot_claim_manifest_equivalence():
    a=sample()
    b=copy.deepcopy(a)
    b["cases"][0].pop("reference_sha256")
    b["cases"][0]["attempts"]=[{"id":"a","status":"failed"}]
    assert not compare(a,b)["reference_manifest_verified"]


def test_configuration_checks_do_not_expose_secret_values():
    settings=Settings(_env_file=None,jwt_secret="x"*40,business_db_password="private-A",
        app_db_password="private-B",sql_schema_drift_check=True)
    result=settings_checks(settings)
    assert result["jwt_secret_configured"] and result["schema_drift_gate_enabled"]
    assert "private-A" not in str(result) and "private-B" not in str(result)
    assert not settings_checks(settings.model_copy(update={"jwt_secret":"CHANGE_ME"}))["jwt_secret_configured"]


def test_actual_benchmark_usage_shape_and_missing_fields():
    from app.evaluation.compare_runs import stats,reported_calls
    report=sample()
    result=report["cases"][0]["attempts"][0]
    result["usage"]={"workflow_llm_calls":1,"engine_llm_calls":7}
    evidence=stats(report["cases"])
    assert evidence["llm_call_samples"]==1
    assert evidence["total_reported_llm_calls"]==8
    assert evidence["mean_reported_llm_calls"]==8
    assert reported_calls({"usage":{"workflow_llm_calls":1}}) is None
    assert reported_calls({"usage":{"workflow_llm_calls":1,"engine_llm_calls":7,"llm_calls":8}})==8
    assert reported_calls({"usage":{"llm_calls":0}})==0
    assert reported_calls({"usage":{"llm_calls":True}}) is None


def test_complete_local_readiness_report_without_services(monkeypatch):
    from app.evaluation import readiness
    # The offline acceptance environment pins the reviewed security catalog.
    # Any accidental business/app DB or provider call must fail the test.
    from app.database import business,session
    from app.llm import gateway
    def forbidden(*args,**kwargs):
        pytest.fail("Offline readiness must not contact external services")
    monkeypatch.setattr(business,"get_business_engine",forbidden)
    monkeypatch.setattr(session,"get_session_factory",forbidden)
    monkeypatch.setattr(gateway.OpenRouterGateway,"chat",forbidden)
    evidence=readiness.report()
    assert evidence["catalog_tables"]==101
    assert evidence["foreign_key_groups"]==160
    assert evidence["provider_eligible_tables"]==100
    assert evidence["structural_coverage"]["case_count"]==202
    assert evidence["structural_coverage"]["covered_table_count"]==101
    assert evidence["reviewed_business_coverage"]["case_count"]==100
    assert evidence["reviewed_business_coverage"]["covered_table_count"]==20
    assert not evidence["reviewed_business_coverage"]["invalid_case_ids"]
    assert evidence["live_checks"]=="not_requested"
    assert evidence["approved_metadata_tables"] is None
    assert not evidence["metadata_review_complete"]
    assert not evidence["live_accuracy_assessed"]
    assert not evidence["production_approved"]
