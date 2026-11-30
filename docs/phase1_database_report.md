# Phase 1 — Original Database Report

Project: Enterprise Security Company AI Assistant
Specification: `security_assistant_muse_requirements.md` (Section 2 and Phase 1)
Date: 2026-11-30

---

## 1. Attachment identity

| Item | Value |
|---|---|
| Filename | `a_ashfaque.sql` |
| Format | phpMyAdmin SQL dump (plain-text SQL, ASCII) |
| Database name | `a_ashfaque` |
| Originating engine | MariaDB **10.4.28** (per dump header; phpMyAdmin 5.2.1, generated 2026-11-30) |
| Size | **881,484 bytes** (6,077 lines) |
| SHA-256 | `788996ceaf6334b11386402e87ab686ed14507376cbbee5287d8f5b882d6238d` |
| MD5 | `bd322b185597237e3ef547d61132f563` |
| Content type | Schema **plus** data (101 `CREATE TABLE`, 109 `INSERT` statements) |

The original file is preserved unchanged at its supplied location; all work is done
against an isolated restored copy (see §3). The file was fully inspected **before**
any execution, as required by spec §2.1.

## 2. Safety review of the dump (performed before execution)

The dump was scanned statement-by-statement before being run anywhere:

| Check | Result |
|---|---|
| `DROP TABLE` / `DROP DATABASE` | **None** |
| `DELETE FROM` / actual `DELETE` statements | **None** |
| `TRUNCATE` | **None** |
| `GRANT` / `CREATE USER` | **None** |
| Stored routines (procedure/function), triggers, events, views | **None** |
| `CREATE DATABASE` / `USE` | **None** (target DB is chosen by the import command) |
| Actual `UPDATE` / data-modifying statements | **None** (the only `UPDATE` occurrences are `ON UPDATE current_timestamp()` column definitions) |
| `ALTER TABLE` (275) | Only phpMyAdmin-standard key/constraint steps: `ADD PRIMARY KEY`, indexes, `AUTO_INCREMENT`, and `ADD CONSTRAINT … FOREIGN KEY` |
| External references | Only inert text: the phpMyAdmin homepage URL in the header comment and `example.local` placeholder URLs inside document rows. No `LOAD DATA`, `LOAD_FILE`, `OUTFILE`, or linked-server constructs |

One design note: several foreign keys are declared `ON DELETE CASCADE`. That is a
schema property of the source system, not a statement executed by the dump; it is
recorded here because it matters for any future write-path design. This application
will only ever read this database.

**Conclusion:** the dump was safe to restore into an isolated development database.

## 3. Import / restore status

- Engine installed in the development VM: **MariaDB 10.11.14** (native install, no Docker).
- Restored into an **isolated** database named **`a_ashfaque_dev`** — a development
  copy. The original attachment was not modified, and no statement was run against
  any live/company database.
- Import result: **zero errors, zero warnings**.

## 4. Reconciliation results

Counts taken from the dump file were reconciled against exact `COUNT(*)` queries on
the restored copy:

| Measure | In dump file | In restored copy | Match |
|---|---:|---:|---|
| Tables | 101 | 101 | ✅ exact |
| Foreign-key constraints | 160 | 160 | ✅ exact |
| Total data rows (tuple count vs sum of `COUNT(*)`) | 1,357 | 1,357 | ✅ exact |

Key tables verified individually (dump vs restored): `users` 7, `sites` 3,
`customers` 3, `shifts` 3, `shift_assignments` 2, `attendance_records` 14,
`leave_balances` 12, `invoice_lines` 10, `people_documents` 31,
`permissions` 115, `role_permissions` 374, `lucid_chunks` 40,
`schema_migrations` 115.

## 5. Honest note on the character of the data

The owner has confirmed this file **is** the project's test database and the system
is to be built on it. That makes it the authoritative source for this project
(spec §2) — but the data's character must be stated plainly:

- The records are **demo/synthetic in character, not real company records**:
  - Core operational rows are test identities: `@test.local` e-mail addresses,
    names such as "Guard One", "Demo Dispatch", "Demo HR", three Dubai demo sites,
    3 shifts, 7 users, 14 attendance records.
  - Many peripheral tables contain literal placeholder values (`synthetic_01` …
    `synthetic_10`), including in their status columns (16 status columns have no
    other values — see `business_metadata_draft.md` §4).
  - `lucid_documents` / `lucid_chunks` hold unrelated sample texts (a Turkish novel
    excerpt, lecture notes, an appliance manual), not company documents.
  - Large row counts in a few tables are system data, not business volume:
    `role_permissions` 374, `permissions` 115, `schema_migrations` 115.
- **Consequence (per spec §2.2):** this database is valid for schema analysis,
  Text-to-SQL development, integration and functional testing. It must **not** be
  presented as validation against real company data, and no real-data accuracy
  figure (including the 99% target) can be claimed from it. Real-data accuracy
  remains **unverified** until a populated production copy is supplied and
  evaluated separately.

## 6. Sensitive data found (handling rule)

The schema contains sensitive columns, including password hashes (`users.password`,
bcrypt), `users.passport_number`, bank-account fields, and token fields
(`accounting_connections.access_token_enc` / `refresh_token_enc`,
`password_reset_tokens.token_hash`, device/QR/scan tokens).
**22 columns are flagged `sensitive` in `schema_catalog.json`** by name pattern
(pattern-based flagging is deliberately conservative — a few flagged items are
identifiers or metadata rather than secrets, e.g. `bank_account_id`,
`token_expires_at`; the flag means "review before any exposure", and the true
secrets among them are hard-blocked). No sensitive **values** appear in any Phase 1
deliverable. These columns must be blocked/masked in the semantic layer and never
sent to an LLM (spec §2.3, §12).

## 7. Phase 1 deliverables produced

| Deliverable | Location |
|---|---|
| This report | `docs/phase1_database_report.md` |
| Machine-readable schema catalog (all tables, columns, PKs, FKs, indexes, exact row counts, sensitive flags) | `docs/schema_catalog.json` |
| Human-readable schema inventory grouped by business module | `docs/schema_inventory.md` |
| Business metadata draft (confirmed rules, actual status values, candidate definitions, open questions) | `docs/business_metadata_draft.md` |

## 8. Blockers and open questions

**Blockers:** none for Phase 1 completion. Restore, reconciliation and cataloguing
are complete and verified.

**Open questions** (full list with evidence in `business_metadata_draft.md` §6):
the governing column for "active" user (Q1), deployed-vs-blocked conflict for
user_id 4 (Q2), deployment time semantics (Q3), probation (Q4), site status
vocabulary (Q5), real vocabularies for the 16 synthetic status columns (Q6),
guard identity signal (Q7), attendance semantics (Q8), "available guard" (Q9),
lucid-documents scope (Q10), device status reading (Q11).

**Phase 1 exit-gate status (spec §20):** attachment identity ✅ documented;
schema inventory ✅ complete; import status ✅ clean and reconciled;
known blockers ✅ none; business definitions — **owner-confirmed for the two
general rules (test-DB authority; status 1/0 rule); all other definitions are
explicitly pending owner approval** in the metadata draft.
