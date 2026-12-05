# Universal company assistant — final acceptance

## Implemented validation infrastructure

The default security company retains its 100-case benchmark. GitHub Actions
has separate offline regression, frontend build and synthetic factory pilot
jobs. The factory job uses fresh MariaDB, PostgreSQL, Redis and Qdrant
services; synthetic-only credentials in that job are intentionally disposable.
No real company dump, external model key or real customer records are needed.

The factory fixture contains 3 lines, 3 machines and 3 event records, including
zero-match and duplicate-event cases. Ten independently specified references
are compared to fixed expected rows in the actual MariaDB engine. The tests
also cover the production symbolic engine with a scripted model, reviewed
column grants, rejected writes/cross-schema queries, startup binding, pilot
authentication, denied non-admin access, and conversation ownership.
A scripted model is NOT an LLM accuracy test. This synthetic dataset is not
the second real company's data; multilingual benchmark reference questions
are not tests of the model's language understanding. Live RAG retrieval,
follow-up interpretation and model generalization need independent testing.

## Run offline regressions

From the checkout root with installed project dependencies:

    source .venv/bin/activate
    bash scripts/acceptance/offline.sh

The synthetic pilot harness is invoked only on disposable dedicated services
by the CI workflow. It is deliberately not part of legacy Codespaces startup.
Do not run it on your company's database. See the workflow for fixture
environment requirements.

## Real-company acceptance gate

Run the existing security benchmark and the reviewed suite for the separate
pilot company. Use at least 100 independently reviewed answerable questions
per company, preferably 1000+ unseen questions for a serious 99% claim.
Run on stable data and test counterexample data states in separately
provisioned fixtures, never mutate real business data. Export the benchmark
JSON from the frontend. Preserve first attempts, including outages, instead
of replacing them with successful retries.

Independently review the first executed SQL against the complete question,
business definitions, actual schema, grain, eligibility, filters, units and
zero/NULL preservation. Equal results alone do not establish semantic
correctness. Save a private JSON object keyed by case ID, for example:

    {
      "q001": {
        "sql_sha256": "<SHA256 of exact first generated_sql UTF-8 text>",
        "semantic_correct": true,
        "reviewer": "<independent reviewer identity>"
      }
    }

Use the exact reviewed manifest associated with that report:

    PYTHONPATH=backend .venv/bin/python -m app.evaluation.release_gate \
      --manifest backend/app/evaluation/questions.json \
      --report storage/private/benchmark-report.json \
      --reviews storage/private/semantic-reviews.json \
      --target 99 --minimum-cases 100

This calculates first-attempt result passes / all questions and independently
reviewed semantic passes / all questions. Inconclusive, missing, technical
failure and untested cases cannot inflate the score. Wrong or absent review
hash does not count. This is an offline report, not a signed attestation:
trusted operator must verify report provenance and reviews. It NEVER enables
production or modifies settings.

## Required real release evidence

- All relevant offline, integration and frontend checks pass on the released
  commit; record actual test results.
- Compare old and new workflows on the same security data/model config and
  questions. Require no regression, not just a different coverage denominator.
- Run the independent release gate for each company's suite; address all
  technical failures and independently review SQL.
- Verify domain scope, multilingual answers, clarification, genuine follow-up
  references, document retrieval/citations, grounded final answers, RBAC,
  credential denial, cross-user memory, and no cross-company resource reuse.
- Review service access controls and isolation from real deployment network;
  inspect live read-only grants and schema; verify backup/restore and rollback.
- Record throughput, latency and provider cost on representative workload.
- Keep generic_pilot admin-only until these gates are satisfied and a separate
  reviewed production rollout is implemented. Do not interpret a test or
  report passing as automatic activation.

No claim of 99% or production readiness is justified without the actual
evidence. Keep private benchmark exports, semantic reviews, DB credentials
and customer data out of Git.

## Durable live benchmark runner

With the actual backend running locally, an administrator can run the same
benchmark API without keeping a browser tab open. This makes real model
calls and persists confidential result data. Use a new filename per run.
The password is read interactively; it is not printed or saved. The runner
checkpoints every first attempt and stops on detected provider/transport
failures rather than retrying an ambiguous request. It never approves a
release. A interrupted suite remains incomplete and cannot pass the gate.

    .venv/bin/python scripts/acceptance/live_benchmark.py \
      --email admin@security-assistant.local \
      --output storage/private/security-acceptance.json \
      --confirm-live-model-calls

The same command works in a separate generic pilot with its own admin email.
Run each company with its own manifest and independent semantic reviews.
