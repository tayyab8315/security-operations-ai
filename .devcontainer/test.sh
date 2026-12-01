#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../backend"
# Full suite makes real model calls and requires the reviewed data and services.
if [ "$#" -gt 0 ] && [ "$1" = "--full" ]; then
  shift
  ../.venv/bin/python -m pytest tests/ -q "$@"
else
  ../.venv/bin/python -m pytest -q tests/test_sql_validator.py tests/test_gateway_providers.py \
    tests/test_agent_tools.py tests/test_retrieval_ranking.py tests/test_sql_correctness.py "$@"
fi
