#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
# Explicit offline subset. No live model calls, real data imports or writes.
export COMPANY_PILOT_ENABLED=false
export COMPANY_PROFILE_PATH=company_profiles/security_company/profile.json
export SCHEMA_CATALOG_PATH=docs/schema_catalog.json
export BUSINESS_DB_NAME=a_ashfaque_dev
export OPENROUTER_API_KEY="" GEMINI_API_KEY=""
python -m compileall -q backend/app backend/tests scripts/acceptance
PYTHONPATH=backend python -m pytest -q \
 backend/tests/test_company_profile.py backend/tests/test_company_discovery.py backend/tests/test_table_intelligence.py backend/tests/test_table_registry.py \
 backend/tests/test_generic_entities.py backend/tests/test_semantic_requirements.py backend/tests/test_physical_requirements.py backend/tests/test_schema_refresh.py backend/tests/test_relationship_graph.py backend/tests/test_table_intelligence_api.py backend/tests/test_benchmark_coverage.py backend/tests/test_grain.py backend/tests/test_structural_suite.py \
 backend/tests/test_symbolic.py backend/tests/test_semantic_onboarding.py \
 backend/tests/test_company_preflight.py backend/tests/test_company_binding.py \
 backend/tests/test_row_policy.py backend/tests/test_explicit_column_grants.py \
 backend/tests/test_pilot_runtime.py backend/tests/test_benchmark.py \
 backend/tests/test_sql_validator.py backend/tests/test_sql_correctness.py \
 backend/tests/test_structured_recovery.py backend/tests/test_retry_policy.py backend/tests/test_business_expansion.py backend/tests/test_release_gate.py backend/tests/test_acceptance_evidence.py backend/tests/test_intent_preservation.py \
 backend/tests/test_semantic_scope_regressions.py \
 backend/tests/test_semantic_conflicts.py \
 backend/tests/test_contextual_memory.py backend/tests/test_rag_security.py backend/tests/test_relationship_suite.py \
 backend/tests/test_agent_tools.py backend/tests/test_retrieval_ranking.py backend/tests/test_response_format.py backend/tests/test_chat_sql_visibility.py \
 backend/tests/test_performance_paths.py backend/tests/test_scope_review.py backend/tests/test_conversational_intelligence.py backend/tests/test_gateway_providers.py backend/tests/test_generic_prompt_contract.py backend/tests/test_intent_contract.py
