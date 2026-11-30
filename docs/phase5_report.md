# Phase 5 Report — Agentic Orchestration (LangGraph, Memory, Multilingual, Hybrid)

**Project:** Enterprise Security Company AI Assistant
**Status:** Implemented and partially live-verified. All deterministic machinery
(routing, follow-up resolution, retrieval fix, memory, verification,
fallbacks) is verified by tests. Live database-route turns could NOT be
verified in this phase because the OpenRouter **free-tier daily quota
(50 requests/day, account-wide) was exhausted** by Phases 3–5 usage earlier
the same day — see "Live results" for the exact evidence. No result in
this report is fabricated; every failing test is named.

## What was built

### Graph (app/workflows/graph.py, LangGraph 1.2.24)
Typed state `ChatState` (request/conversation ids, caller scope, raw and
resolved question, detected language, route, db/doc results, verification,
retry counter, history, context summary, final answer, citations, data).

```
START → context → supervisor ─┬→ database ─┐
                              ├→ document ─┤→ verification → respond → persist → END
                              ├→ hybrid ───┘
                              ├→ general ───────→ persist → END
                              └→ clarify ───────→ persist → END
```

- **context (§4.2):** deterministic language detection (Urdu script →
  `urdu`; Roman-Urdu marker scoring → `roman_urdu`; else `english`).
  Follow-ups are rewritten to standalone questions: deterministic
  carry-over rules first (deployed→active refinement, deployed→site,
  "What about <Name>?" entity swap that deliberately does NOT inherit old
  filters, policy follow-ups), otherwise ONE LLM rewrite call with the
  recent history. A referential message with no history routes to
  clarification instead of guessing.
- **supervisor (§4.1):** deterministic classification first — greetings /
  capability questions → `general` (zero data calls); sensitive-data
  demands (passwords, passports, tokens…) → denial without touching any
  data workflow; spreadsheet mentions → deterministic pointer to the
  Phase 4 analysis endpoint; keyword scoring (on the question AND, for
  Roman Urdu, on its English expansion) → `database` / `documents`;
  compound "how many …, and what does the policy say …" → `hybrid` with
  the question split into DB and document sub-questions. One LLM
  classification call only when rules are silent; failure → clarification.
  The router never bypasses RBAC — branches call the Phase 3/4 services,
  which enforce it.
- **database branch:** calls Phase 3 `TextToSQLEngine.ask()` directly
  (permission-filtered schema, SQLGlot validation, guard row-scoping,
  read-only execution all unchanged).
- **document branch:** calls Phase 4 `rag_service.retrieve()` (permission
  filter inside Qdrant unchanged) and applies the same dense-score floor
  as `/api/documents/query` for insufficient-evidence.
- **hybrid branch (§4.6):** runs both branches; the response prompt keeps
  "DATABASE FACTS" and "DOCUMENT PASSAGES" as separate labelled blocks.
- **verification (§4.7):** builds the locked evidence set — every number
  in the DB rows/summary, the document chunk texts, and the question.
  The response draft is rejected if it contains any number outside that
  set; one bounded regeneration, then a deterministic fallback (verified
  DB summary and/or the top evidence passage verbatim). Citations are
  built from chunk payloads, never invented.
- **response (§4.8):** one LLM call (task `response`) instructed to answer
  in the user's language with locked figures. General/clarification/
  denial/insufficient-evidence answers are deterministic templates in
  English / Roman Urdu / Urdu script — no LLM, no numbers.

### Conversation memory (§9)
- **Checkpointer:** official `langgraph-checkpoint-postgres` 3.2.1
  `PostgresSaver` against the application PostgreSQL DB (its own
  `checkpoints`/`checkpoint_blobs`/`checkpoint_writes` tables via
  `saver.setup()`), thread id `conv-<conversation_id>`. Graph state —
  including history and context summary — is in PostgreSQL, so it
  survives process restarts.
- **Message log:** Alembic migration `0004_phase5_chat` adds
  `conversations` + `chat_messages`; the API writes both turns of every
  chat. Conversations are strictly per-user (another user's id → 404).
- **Endpoints:** `POST /api/chat`, `GET /api/chat/conversations`,
  `GET /api/chat/conversations/{id}/messages`. Every chat turn is audited
  (`chat.turn` with route, language, usage, branch statuses).
  `/api/query` and `/api/documents/query` are unchanged.

### Roman Urdu document fix (Phase 4 defect)
Phase 4's miss (`Salana chutti kitne din milti hai?`, cosine ≈ −0.04) is
fixed by query translation/expansion before retrieval
(app/workflows/language.py): a curated RU→EN term mapping with a coverage
heuristic; when coverage is low (or the question is Urdu script), one LLM
translation call is used, with the mapping as offline fallback. The
answer is still generated for the user's language; retrieval runs on the
English expansion.

## Test results (actual runs)

### Routing unit tests — `tests/test_phase5_routing.py`: **5/5 passed**
Engine/RAG/gateway replaced by counting fakes (no LLM):
greeting (RU) → general with **zero** engine/RAG calls; policy question →
documents (engine 0); count question → database (RAG 0); password demand →
denied with zero calls and no secret material; referential opener with no
history → clarification.

### Live chat suite — `tests/test_phase5_chat_live.py`: **3/10 passed**
Run once, batched, against the real services and real data:

| Test | Result | Evidence |
|---|---|---|
| Turn 1 deployed count | **FAIL** | Engine LLM call rejected (see quota note); answer was the engine error text, data empty |
| Turn 2 follow-up "of them are active" | **FAIL** | Deterministic rewrite produced the correct standalone question ("How many of them are active?" — resolved via deployed/active rule); engine call rejected |
| Turn 3 follow-up site | **FAIL** | Rewrite correct; engine call rejected |
| Turn 4 entity swap "Guard Two" | **FAIL** | Rewrite correct (no inherited filters); engine call rejected |
| Turn 5 policy follow-up | **PASS** | Route switched to documents; Employee Separation & Final Settlement Policy cited. Answer was the deterministic evidence-excerpt fallback (LLM draft call also rejected) |
| Hybrid (left count + separation policy) | **FAIL** | Route = hybrid and separation document retrieved/cited; DB half failed on the rejected engine call, so the count assertion failed |
| Roman Urdu DB question | **FAIL** | Route = database, language = roman_urdu (both correct); engine call rejected |
| Roman Urdu document question (Phase 4 miss) | **PASS** | **The fix works:** via English expansion the Leave Policy fixture was retrieved and cited, and the answer contains the verified entitlement (14). Answer text was the evidence-excerpt fallback |
| General greeting (live) | **PASS** | Route general, no data claimed |
| Persistence across app restart | **FAIL** | History/messages and conversation list verified from a **new app instance** (message log + checkpoints in PostgreSQL); the follow-up turn resolved correctly from checkpointed history, but its engine call was rejected, so the value assertion failed |

### Quota evidence (why the DB turns fail)
Direct diagnostic calls after the run: the primary model
(`nvidia/nemotron-3-ultra-550b-a55b:free`) **and** three other free
models all return `429 {"message": "Rate limit exceeded:
free-models-per-day … X-RateLimit-Limit: 50"}` — the account's daily
free-model bucket (50/day) is exhausted; it resets at 00:00 UTC. The
engine's fallback (`google/gemma-4-31b-it:free`) additionally returns
404 because that model is served only by `google-ai-studio`, which is
not in the owner's provider allowlist (`Nvidia,Google`) — and removing
the restriction in diagnostics still returned the same daily-limit 429,
so no configuration change available today would have made the DB turns
pass. **Successful LLM completions during the Phase 5 live run: 0** —
every pass above came from deterministic routing, retrieval, templates,
or the evidence-excerpt fallback, which is exactly the failure behaviour
the design intends (no fabricated numbers were ever returned).

**Re-run after the quota reset:**
`cd backend && ../.venv/bin/python -m pytest tests/test_phase5_chat_live.py -v`
Expected additional LLM usage: ≈ 17–25 calls.

### Regression (routine suite, live-LLM files excluded)
67 passed, 3 failed — all three failures are pre-existing live-LLM tests
failing on the same 429 (`test_query_api` end-to-end ×2; the Phase 4
permission test, whose retrieval-level security assertion **passed** and
which failed only when the RAG answer call returned HTTP 500/429).
Excluded by design: `test_text_to_sql_eval.py` (Phase 3 live eval),
`test_real_corpus_eval.py`, and the Phase 4 grounded-answer test — all
LLM-dependent.

### LLM usage in Phase 5
≈ 55 HTTP attempts total (live suite ≈ 40 incl. gateway retries and the
engine's fallback attempts, diagnostics 7, regression live tests ≈ 8);
successful completions ≈ 0 (quota). Routing suite: 0 (fakes by design).

## Environment note (operational)
During this phase the VM cell again lost its apt-installed servers
(PostgreSQL/MariaDB/Redis binaries and their `/var/lib` data). Everything
was rebuilt from home-persisted assets: fixed a dead apt mirror
(`mirror.cogentco.com` removed from `ubuntu.sources`), reinstalled the
servers, restored MariaDB from the owner's original dump, applied
migrations 0001–0004, re-seeded the admin (new credentials written to the
same protected file), and re-ingested the 8 real policy documents
(121 chunks; the per-page OCR cache in `storage/` was reused). Qdrant's
storage lives in the home directory and survived intact.

## Limitations
- Live verification of database-route chat turns and of LLM-drafted
  response prose is **pending the daily quota reset**; the underlying
  engine was verified 15/15 in Phase 3 earlier the same day (same model,
  same code path) before the quota ran out.
- The engine's fallback model can never succeed under the current
  provider allowlist (google-ai-studio not allowed) — owner decision:
  widen the allowlist or pick a fallback served by Nvidia/Google Vertex.
- Follow-up rewriting covers the common shapes deterministically; rarer
  phrasings depend on one LLM rewrite call whose quality on the free
  model is unverified (it was quota-blocked in this phase).
- Response latency on the free tier remains 10–25 s per generation
  (Phase 3 measurement); chat turns needing two generations inherit that.
- Checkpoint state stores permission-filtered rows (capped) for context;
  historical results are never re-served as fresh answers — every turn
  re-runs its branch against current data.

## Still owed (Phase 6/7)
- Phase 6: React frontend (chat UI over `/api/chat` + SSE), admin portal.
- Phase 7: the ~1,000-case §17 acceptance evaluation (incl. re-running
  this phase's live suite after quota reset as part of it), load tests,
  BGE reranker, and production hardening (bound SQL parameters).
