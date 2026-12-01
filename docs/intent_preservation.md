# Intent preservation and conversational correctness

Normal social and out-of-scope responses are generated from the original question, bounded previous user messages and approved identity/capability facts. They are independently reviewed and have no retrieval tools. Fixed safe responses remain only as failure fallbacks. The assistant does not answer unrelated general knowledge.

Supervisor extracts structured data intent. Schema selection receives the original and normalized questions, prior user questions for follow-ups and confirmed metric definitions. Conflicting confirmed scalar metric labels fail closed. A confirmed metric selection is locked during retry. SQL generation and independent review receive original intent as well as normalized text, plan and parsed SQL. The confirmed active guard count remains independent of deployment. Direct filtered LEFT JOIN foreign-key counts are conservatively rejected, including the previously observed deployed-guard counting error. Some legitimate independent FK counts may need separate aggregation; this check does not cover arbitrary derived tables or CTEs. Confirmed business rules and permissions remain unchanged. The classifier and critic are probabilistic; no claim of perfect intent detection or 99% accuracy.

Request-scoped workflow/engine instances avoid shared mutable request counters and model metadata; checkpoint persistence remains shared. Same-conversation concurrent writes and provider cooldown sharing across requests require separate work. Additional calls may increase latency. Full structural refactoring is outside this patch.

Test:
    PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_intent_preservation.py backend/tests/test_conversational_intelligence.py backend/tests/test_company_scope.py backend/tests/test_dynamic_intelligence.py backend/tests/test_sql_correctness.py backend/tests/test_response_format.py -q
