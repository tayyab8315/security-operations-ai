# Phase 4 Report — Document RAG + Structured Spreadsheet Analysis

**Project:** Enterprise Security Company AI Assistant
**Phase:** 4 (spec §6, §7, §20 Phase 4)
**Status:** Complete — hybrid RAG over the owner's REAL policy corpus (OCR'd
scanned PDFs) + synthetic-fixture mechanics tests + structured spreadsheet
analysis. All numbers below are from actual runs in this VM.

---

## 1. What was built

| Area | Implementation |
|---|---|
| Ingestion service | `app/ingestion/service.py` — shared by the HTTP API and the bulk script: validation (extension + size ≤ 20 MB), sha256 dedup per owner, file stored under `storage/documents/<doc_id>/`, parse → chunk → chunk-metadata rows → embed + index. Audit on upload/delete. |
| Parsers | `app/ingestion/parsers.py` — PDF (pypdf, per-page, heading heuristics incl. Title-Case PDF headings), DOCX (python-docx, Heading styles + tables), TXT/MD, HTML (stdlib), XLSX/CSV rendered as sheet text. |
| OCR | `app/ingestion/ocr.py` — pdftoppm @300 DPI → **Tesseract** (TSV, per-word confidence). Per-page text cached under `storage/ocr_cache/<sha256>/` (content-keyed, incremental — an interrupted run resumes). A scanned PDF with OCR unavailable would be stored as `needs_ocr` with NO fabricated text. |
| Chunking | `app/ingestion/chunking.py` — structure-aware: never crosses section/page boundaries, ~800 chars target, 100-char overlap on long blocks, section kept as parent context. |
| Embeddings | Dense: **fastembed `paraphrase-multilingual-MiniLM-L12-v2` (384-dim)** — see §3 for why not BGE-M3. Sparse: local hashed-TF encoder → Qdrant sparse vector with server-side **IDF** modifier (BM25-style). |
| Retrieval | `app/rag/store.py` — Qdrant collection `documents` (dense + sparse). **Permission filter inside the Qdrant query** (`owner_id == caller OR caller role ∈ allowed_roles`) for BOTH dense and sparse candidate lists; fusion by **Reciprocal Rank Fusion (k=60)** in code, top_k=5 default, candidate_k=30. |
| Grounded answers | `app/rag/service.py` — LLM (existing OpenRouter gateway, task `rag`) sees ONLY retrieved chunks; citations are built from chunk payloads (title/section/page), `[n]` markers select cited chunks. Empty retrieval or best dense score < 0.22 → explicit `insufficient_evidence`, **no generated answer**. Every query audited. |
| APIs | `POST /api/documents/upload`, `POST /api/documents/query`, `DELETE /api/documents/{id}` (owner or admin), `POST /api/analysis/spreadsheet` — all JWT-protected. |
| Spreadsheet analysis | `app/analysis/spreadsheet.py` — structured JSON operations only (`filter`, `group_aggregate`, `pivot`, `describe`, `sort_limit`); pandas on in-memory frames, column/op validation, row cap 20,000, result cap 500. Blank (null) reported distinctly from zero in `describe`. No LLM code, no file/network functions. (DuckDB not used — pandas covers the required ops; noted as a gap vs §7's letter.) |
| App DB | Alembic `0003_phase4_documents`: `documents` + `document_chunks` (citations/deletion metadata). |
| Bulk ingestion | `scripts/ingest_real_corpus.py` — ingests the owner's PDFs through the same service layer as the API. |

## 2. REAL corpus — ingestion results (owner's company policies)

All 8 PDFs are scanned images (pdftotext extracts zero text — verified in
Phase 4 planning). OCR engine: **Tesseract via pdftoppm 300 DPI** for all.
Default audience: all authenticated roles (admin, dispatcher, guard, client)
— these are company-wide policies; recorded as the ingestion choice.
Files and OCR text live ONLY in the gitignored `storage/` area.

| Document | Pages | OCR chars | Mean OCR conf. | Chunks | Status |
|---|---:|---:|---:|---:|---|
| Gratuity Policy | 6 | 8,287 | 91.1 | 14 | indexed |
| Mobile Phone Policy & Procedure Rev 2 | 5 | 5,888 | 95.0 | 10 | indexed |
| Hiring Authority Matrix US Group | 5 | 4,619 | 88.3 | 9 | indexed |
| Retirement Policy US Group | 5 | 7,133 | 88.4 | 13 | indexed |
| Salary Disbursement Policy & Guideline | 5 | 7,113 | 84.5 | 13 | indexed |
| Inward/Outward Gate Passes Policy | 10 | 19,055 | 86.5 | 32 | indexed |
| Capability Building Policy — US Group | 4 | 5,406 | 80.2 | 10 | indexed |
| Employee Separation & Final Settlement Policy | 6 | 11,757 | 85.2 | 20 | indexed |
| **Total** | **46** | **69,258** | **≈87 avg** | **121** | |

OCR quality note: mean per-word Tesseract confidence 80–95 per document.
Spot-checks: distinctive facts used in the eval (retirement ages, gratuity
rate, 48-hour resignation forwarding, salary disbursement day) were read
directly from the OCR text and matched the documents' content; dense
tables (Hiring Authority Matrix) OCR noticeably worse than prose — matrix
cell-level questions are the weakest area.

## 3. Embedding / reranker reality (honest)

- **BGE-M3 (spec default) was NOT used.** Its weights are ~2.3 GB and its
  runtime footprint exceeds what this VM offers (7.9 GB total RAM shared
  with MariaDB/PostgreSQL/Qdrant/Redis + the app; measured free RAM during
  Phase 4 runs was 0.2–2 GB). The fallback that actually runs here is
  `paraphrase-multilingual-MiniLM-L12-v2` via fastembed (ONNX, 384-dim,
  measured peak RSS ≈ 652 MB, model load ≈ 50 s cold).
- Measured cross-lingual behaviour: EN↔Roman-Urdu cosine ≈ **-0.04**
  (MiniLM knows Urdu script, not Roman transliteration) — the Roman Urdu
  fixture question missed retrieval (see §4). This is a known limitation,
  not hidden.
- **Reranker (BGE cross-encoder) NOT implemented** — RRF order is the
  ranking. Given the eval results below it was not the bottleneck; it
  remains a Phase 7 optimization candidate. No fake rerank scores exist.

## 4. Test results (actual runs)

Full suite (excluding the Phase 3 live-eval file, which was run in
Phase 3): **68 passed, 0 failed** — including all Phase 2/3 tests.

### 4a. REAL corpus eval (`tests/test_real_corpus_eval.py`) — 2 passed
- **Retrieval: 10/10 questions** had the expected document **and page**
  in the top-3 hybrid results. Questions cover gratuity rate &
  non-payability period, retirement age & gift, mobile eligibility, gate
  pass types, resignation forwarding time, salary disbursement timing,
  training responsibility, hiring-matrix purpose. Ground truth = document
  + page verified by reading the OCR text.
- **Grounded answer: PASS** — retirement-age answer contained both values
  (60 / 55) with a citation to the Retirement Policy document.
- Guard-role spot check: a guard (non-owner) retrieves the all-roles real
  policies correctly (permission filter admits by role).

### 4b. Fixture mechanics (`tests/test_documents.py`, synthetic fixtures) — 8 passed
- Ingestion of PDF/DOCX/MD fixtures → parsed, chunked (>0), indexed;
  duplicate upload returns the existing document; bad extension and
  21 MB oversize uploads rejected (400).
- **Retrieval eval on fixtures: 7/8** — the miss is the Roman Urdu
  question (see §3). English questions hit the expected document+section
  in top-3 in all 7 other cases.
- **Grounded answer: PASS** — clock-in answer contains "15" and cites the
  Attendance Policy fixture.
- **Permission: PASS at retrieval level** — a guard-role user's hybrid
  search returns ZERO chunks from the admin-only payroll fixture, and the
  API answer contains none of its distinctive content.
- **Deletion: PASS** — after DELETE, the document's chunks no longer
  appear in retrieval; file + DB rows + Qdrant points removed.

### 4c. Spreadsheet analysis (`tests/test_spreadsheet.py`) — 6 passed
group_aggregate, filter, pivot values equal independently computed pandas
results in the tests; `describe` distinguishes the 1 blank hours value
(null_count=1) from the 1 genuine zero (zeros=1); unknown column → 400;
unauthenticated → 401/403.

**LLM calls in Phase 4:** ≈ 7 total (grounded-answer + guard-query calls
across the fixture test runs, plus 1 real-corpus grounded answer). All
other tests are deterministic/local.

## 5. Honest gaps & limitations

1. **PaddleOCR not attempted; Docling not used.** PaddleOCR (spec-named)
   pulls the heavy PaddlePaddle stack — not viable in this VM's RAM
   alongside the other services; Tesseract is the working engine and
   `app/ingestion/ocr.py` is the single swap-in point. Docling likewise
   pulls a multi-GB torch stack; the lighter parsers cover the required
   formats. PPTX and image uploads are NOT yet in the allowed-extension
   list (§6.1 mentions them).
2. **Reranker pending** (see §3); retrieval parameters (candidate_k=30,
   RRF k=60, dense floor 0.22) are configured defaults, benchmarked only
   against the small evals above — the §17-scale benchmark is Phase 7.
3. **Roman Urdu / transliteration retrieval is weak** with the current
   embedding model (measured above). Urdu-script text was not tested
   (no Urdu-script fixture/corpus document exists yet).
4. OCR table-heavy pages (authority matrices) have lower fidelity;
   chunk sections are empty for OCR documents (page-level citations only).
5. **Environment incident (operational):** the VM cell restarted twice
   during Phase 4, wiping system-installed services and /var/lib data.
   Everything was rebuilt from the original dump + migrations + seeds
   (business DB: 101 tables re-restored; app DB re-migrated to 0003 and
   re-seeded). The sha-keyed per-page OCR cache is what made the corpus
   recovery cheap. A dead apt mirror (`mirror.cogentco.com`) that hangs
   `apt-get update` was removed from the sources in the rebuilt cell.
6. Document versioning is schema-ready (`version` column, default 1) but
   re-upload version increments are not implemented; dedup returns the
   existing document.

## 6. What Phase 5 / 6 still owe

- Phase 5: LangGraph orchestration (supervisor routing across SQL/RAG/
  analysis), persistent conversation memory + follow-ups (§9),
  multilingual handling incl. a Roman-Urdu strategy (§8), hybrid
  DB+document questions, verification agent.
- Phase 6: frontend + admin portal (document management UI, ingestion
  monitoring), exports, feedback loop.
- Phase 7: §17-scale evaluation (~1,000 cases), reranker and Docling/
  PaddleOCR upgrades if hardware allows, retrieval benchmarking.
