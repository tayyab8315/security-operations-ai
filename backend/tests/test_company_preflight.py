import json
from types import SimpleNamespace
from pathlib import Path
from app.onboarding.preflight import DeploymentPlan,plan_errors
from app.onboarding.semantic_discovery import digest


def test_configuration_preflight_rejects_shared_resources(tmp_path):
    profile=SimpleNamespace(id="textile_demo")
    raw=json.dumps({"database":"textile_demo_business"}).encode()
    reviewed=b"reviewed"
    active=SimpleNamespace(business_db_name="security_db",business_db_user="secapp_ro",
        app_db_name="security_app",app_db_user="secapp_app",redis_url="redis://localhost:6379/0",
        qdrant_url="http://localhost:6333",qdrant_documents_collection="documents",
        document_storage_root=tmp_path/"security_company")
    plan=DeploymentPlan(company_id=profile.id,catalog_sha256=digest(raw),reviewed_candidate_sha256=digest(reviewed),
        business_db_name="textile_demo_business",business_db_user="textile_demo_ro",
        app_db_name="textile_demo_app",app_db_user="textile_demo_appuser",
        redis_url="redis://127.0.0.1:6380",qdrant_url="http://127.0.0.1:6334",
        qdrant_collection="textile_demo_documents",document_storage_dir=str(tmp_path/"textile_demo"),
        isolation_confirmed=True,separate_jwt_secret_confirmed=True)
    assert not plan_errors(plan,profile,raw,reviewed,active)
    bad=plan.model_copy(update={"redis_url":"redis://127.0.0.1:6379/2","app_db_name":active.app_db_name})
    assert "redis_endpoint_reused" in plan_errors(bad,profile,raw,reviewed,active)
    assert "active_resource_reused:app_db_name" in plan_errors(bad,profile,raw,reviewed,active)
    assert "candidate_or_catalog_changed" in plan_errors(plan,profile,raw+b" ",reviewed,active)
