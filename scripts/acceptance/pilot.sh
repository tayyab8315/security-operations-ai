#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
# Requires DISPOSABLE loopback services with dedicated databases.
test "$ACCEPTANCE_FIXTURE" = disposable
test "$BUSINESS_DB_NAME" = acceptance_factory_business
test "$APP_DB_NAME" = acceptance_factory_app
export COMPANY_PILOT_ENABLED=false
export COMPANY_PROFILE_PATH=company_profiles/security_company/profile.json
export SCHEMA_CATALOG_PATH=docs/schema_catalog.json
export COMPANY_ONBOARDING_UI_ENABLED=false
export OPENROUTER_API_KEY="" GEMINI_API_KEY=""
export SQL_SEMANTIC_REVIEW_ENABLED=true SQL_SEMANTIC_REQUIREMENTS_ENABLED=true SQL_SYMBOLIC_ENABLED=true
export DOCUMENT_STORAGE_DIR="$PWD/storage/private/acceptance/documents/acceptance_factory"
PYTHONPATH=backend python scripts/acceptance/prepare_fixture.py
export COMPANY_PILOT_ENABLED=true
export COMPANY_PROFILE_PATH="$PWD/storage/private/acceptance/profile.json"
export SCHEMA_CATALOG_PATH="$PWD/storage/private/acceptance/catalog.json"
(cd backend && python -m alembic upgrade head)
PYTHONPATH=backend python -m app.company.pilot_live --bind-fresh-resources
PYTHONPATH=backend python scripts/seed_admin.py
PYTHONPATH=backend python -m pytest backend/tests/test_factory_acceptance.py -q
