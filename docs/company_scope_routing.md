# Company-scoped semantic supervisor

The supervisor uses a structured LLM intent decision for every substantive request (except deterministic sensitive-data rejection and unresolved references). Routes are database, documents, hybrid, spreadsheet, company_writing, general (social/capabilities only), out_of_scope, clarification. Invalid or unavailable classification fails closed without retrieval. There is no general-knowledge route. Social replies are generated from validated speech-act labels only; the capability list and out-of-scope response are controlled by the application. Company writing is a tool-free draft based on user-provided facts and requires a separate model review. Spreadsheet chat directs to the existing Analysis page. Database and document agents retain their existing permission/verification controls. New responses use the existing route badge and SQL inspector.

The classifier is probabilistic, not a security boundary. No claim of perfect scope detection or arbitrary-language support; the existing English, Roman Urdu and Urdu language detection remains. LLM classification adds latency and provider dependency; no broad keyword fallback is used. Existing checkpoints remain readable and old messages unchanged. Tests mock decisions to validate the routing contract; live semantic classification needs separate evaluation on real provider models.

Run from repository root:
    PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_company_scope.py backend/tests/test_response_format.py backend/tests/test_phase5_routing.py -q
