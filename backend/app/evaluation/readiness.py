"""Operator-only readiness evidence. No LLM calls, DDL, activation or data reads.

Default mode inspects local reviewed artifacts. Explicit --live checks
connection identities/grants, schema metadata and application migration.
This is not a production approval or a substitute for live benchmarks.
"""
from __future__ import annotations
import argparse
import json
from app.core.config import get_settings
from app.company.registry import get_company_profile
from app.schema_catalog.service import load_catalog
from app.semantic_layer.table_registry import current_binding, latest
from app.schema_catalog.intelligence import structural_inventory, discovery_batches


def settings_checks(settings):
    def configured(value):
        return bool(value and value.strip() and value.strip().lower() not in ("change_me","changeme","password"))
    return {
        "jwt_secret_configured": configured(settings.jwt_secret) and len(settings.jwt_secret)>=32,
        "business_password_configured": configured(settings.business_db_password),
        "application_password_configured": configured(settings.app_db_password),
        "primary_provider_configured": settings.provider_configured(settings.primary_provider),
        "separate_db_principals": settings.business_db_user != settings.app_db_user,
        "semantic_review_enabled": settings.sql_semantic_review_enabled,
        "semantic_requirements_enabled": settings.sql_semantic_requirements_enabled,
        "routing_scope_review_enabled": settings.routing_scope_review_enabled,
        "legacy_approved_queries_disabled": not settings.sql_approved_queries_enabled,
        "schema_drift_gate_enabled": settings.sql_schema_drift_check or settings.sql_schema_detailed_drift_check,
    }


def report(*, live=False):
    from app.evaluation.benchmark import cases
    from app.evaluation.coverage import coverage_report
    from app.evaluation.structural_suite import structural_cases
    from app.company.binding import validate_deployment_binding
    settings=get_settings()
    profile=get_company_profile()
    validate_deployment_binding(settings,profile)
    catalog=load_catalog()
    inventory=structural_inventory(json.loads(settings.catalog_file.read_text(encoding="utf-8")))
    expected,visible=current_binding(catalog)
    structural,excluded=structural_cases(catalog)
    from app.evaluation.relationship_suite import relationship_cases
    relationships,relationship_excluded=relationship_cases(catalog)
    reviewed=[c for c in cases().values() if c["category"] not in ("structural_smoke","structural_relationship")]
    checks=settings_checks(settings)
    output={
        "binding":expected,"catalog_tables":len(inventory),
        "foreign_key_groups":sum(len(t["foreign_keys"]) for t in inventory.values()),
        "provider_eligible_tables":len(visible),
        "provider_excluded_table_count":len(inventory)-len(visible),
        "planned_discovery_batches":len(list(discovery_batches(visible))),
        "reviewed_business_coverage":coverage_report(reviewed,catalog),
        "structural_coverage":coverage_report(structural,catalog),
        "structural_exclusion_count":len(excluded),
        "relationship_coverage":coverage_report(relationships,catalog),
        "relationship_reference_exclusion_count":len(relationship_excluded),
        "configuration_checks":checks,
        "metadata_review_ui_enabled":settings.semantic_table_review_ui_enabled,
        "metadata_runtime_enabled":settings.semantic_table_registry_enabled,
        "live_checks":"not_requested","approved_metadata_tables":None,
        "provider_eligible_columns":sum(len(t["columns"]) for t in visible.values()),
        "approved_metadata_columns":None,
        "live_accuracy_assessed":False,"production_approved":False,
    }
    if live:
        from sqlalchemy import text,inspect
        from app.company.pilot_live import check_business
        from app.database.session import get_session_factory
        live_results={}
        try:
            check_business(settings)
            if settings.sql_schema_detailed_drift_check:
                from app.schema_catalog.change_tracking import detailed_live_errors
                if detailed_live_errors():
                    raise ValueError("Detailed schema drift")
            live_results["business_readonly_schema"]="passed"
        except Exception as exc:
            live_results["business_readonly_schema"]="failed:"+type(exc).__name__
        try:
            with get_session_factory()() as session:
                db,principal=session.execute(text("SELECT current_database(), current_user")).one()
                if db!=settings.app_db_name or principal!=settings.app_db_user:
                    raise ValueError("Unexpected app principal")
                tables=inspect(session.connection()).get_table_names()
                if "semantic_table_revisions" not in tables or "alembic_version" not in tables:
                    raise ValueError("Migration missing")
                versions=session.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
                from alembic.config import Config
                from alembic.script import ScriptDirectory
                from app.core.config import PROJECT_ROOT
                cfg=Config()
                cfg.set_main_option("script_location",str(PROJECT_ROOT/"backend/migrations"))
                if set(versions)!=set(ScriptDirectory.from_config(cfg).get_heads()):
                    raise ValueError("Migration head mismatch")
                row=latest(session,profile.id)
                stored=row.tables if row and all(getattr(row,k)==v for k,v in expected.items()) else {}
                from app.semantic_layer.table_registry import validate_meanings
                descriptions=validate_meanings({name:{**item,"review_questions":["Previously reviewed"]}
                    for name,item in stored.items()},visible)
                output["approved_metadata_tables"]=len(descriptions)
                output["approved_metadata_columns"]=sum(len(t["column_meanings"]) for t in descriptions.values())
                live_results["app_principal_migration"]="passed"
        except Exception as exc:
            live_results["app_principal_migration"]="failed:"+type(exc).__name__
        output["live_checks"]=live_results
    output["configuration_passed"]=all(checks.values())
    output["live_checks_passed"]=live and all(v=="passed" for v in output["live_checks"].values())
    output["metadata_review_complete"]=(output["live_checks_passed"] and bool(visible)
        and output["approved_metadata_tables"]==len(visible)
        and output["approved_metadata_columns"]==output["provider_eligible_columns"])
    return output


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live",action="store_true",help="Connect to configured databases for read-only checks")
    args=parser.parse_args()
    try:
        result=report(live=args.live)
        print(json.dumps(result,indent=2))
        raise SystemExit(0 if result["configuration_passed"] and (not args.live or result["live_checks_passed"]) else 1)
    except Exception as exc:
        print(json.dumps({"error":type(exc).__name__,"production_approved":False}))
        raise SystemExit(2) from None


if __name__=="__main__":
    main()
