# Business Metadata — DRAFT (Phase 1)

Status of this document: **draft for owner approval**. Everything here is either
(a) **CONFIRMED** — stated by the project owner (Faisal), or
(b) **INFERRED-UNAPPROVED** — a candidate derived only from the actual schema/data of
`a_ashfaque.sql`, with the evidence shown. Per spec §5.2/§5.4, inferred metadata must
not be treated as approved business definitions until the owner reviews it.
No definition has been invented: where the evidence is insufficient, the item is
listed under **Open Questions** instead.

---

## 1. CONFIRMED rules (owner-stated)

| # | Rule | Status |
|---|------|--------|
| C1 | The supplied file `a_ashfaque.sql` is the test database, and the system is to be built on this very database. It is the authoritative source for schema, data and validation in this project. | **CONFIRMED** (owner, 2026-11-30) |
| C2 | In **all status-related columns** across the whole database: **1 = active / unblocked** (or similar positive state), **0 = inactive / blocked** (or similar negative state). | **CONFIRMED** (owner, 2026-11-30) |

Note on C2: the rule is stated for numeric status columns. It does not by itself define
the meaning of string/enum status values (e.g. `deployed`, `open`, `approved`), which
are catalogued in §3 and remain INFERRED-UNAPPROVED.

---

## 2. Numeric (1/0) status columns — actual values found

All counts are exact, queried from the restored dev copy. Every numeric status column
found is consistent with rule C2 (only values 0/1 occur).

| Column | Type | Values (value × rows) |
|---|---|---|
| `users.status` | tinyint(1) | 1 × 6, 0 × 1 |
| `customers.status` | tinyint(1) | 1 × 3 |
| `roles.status` | tinyint(1) | 1 × 7 |
| `permissions.status` | tinyint(1) | 1 × 115 |
| `vendors.status` | tinyint(1) | 1 × 3 |
| `shifts.status` | tinyint(1) | 1 × 3 |
| `bank_accounts.status` | tinyint(4) | 1 × 10 |
| `leave_types.status` | tinyint(4) | 1 × 3 |
| `leave_approval_policies.status` | tinyint(4) | 1 × 2 |
| `onboarding_templates.status` | tinyint(4) | 1 × 2 |
| `shift_swap_approval_policies.status` | tinyint(4) | 1 × 1 |
| `patrol_assignments.status` | tinyint(1) | 1 × 1 |
| `patrol_checkpoints.status` | tinyint(1) | 1 × 2 |
| `patrol_sequences.status` | tinyint(1) | 1 × 1 |
| `report_bi_destinations.status` | tinyint(1) | 1 × 10 |
| `report_custom_definitions.status` | tinyint(1) | 1 × 10 |
| `report_jobs` — see §4 (string, synthetic) | — | — |
| `report_saved_views` — no status column | — | — |
| `report_schedules.status` | tinyint(1) | 1 × 10 |
| `worker_badge_definitions.status` | tinyint(1) | 1 × 3 |
| `worker_rewards.status` | tinyint(1) | 1 × 3 |
| `user_devices.status` | tinyint(4) | 0 × 1 (only row) |
| `user_status_history.from_status` | tinyint(4) | 1 × 5, 0 × 5 |
| `user_status_history.to_status` | tinyint(4) | 0 × 5, 1 × 5 |
| `assets.status_flag` | tinyint(1) | 1 × 7, 0 × 1 |
| `fleet_vehicles.status_flag` | tinyint(1) | 1 × 3 |
| `tax_codes.is_active` | tinyint(4) | 1 × 2 |
| `customers.portal_enabled` | tinyint(1) | 1 × 3 (flag, not a status) |
| `sites.tracking_enabled` | tinyint(1) | 1 × 3 (flag, not a status) |

---

## 3. String / enum status columns — actual values found

| Column | Values (value × rows) |
|---|---|
| `users.employment_status` | `active` × 6, `probation` × 1 |
| `shifts.publish_status` | `published` × 3 |
| `shift_assignments.status` | `deployed` × 2 |
| `sites.status` | `open` × 3 |
| `attendance_records.status` | `approved` × 10, `closed` × 2, `open` × 1, `rejected` × 1 |
| `leave_requests.status` | `approved` × 1, `pending` × 1, `rejected` × 1, `cancelled` × 1 |
| `leave_approval_steps.status` | synthetic placeholders — see §4 |
| `applicants.stage` | `applied`, `screening`, `documents`, `interview`, `offer`, `rejected` × 1 each |
| `assets.status` (enum) | `available` × 5, `assigned` × 3 (enum also allows `maintenance`, `retired`, `lost`) |
| `asset_assignments.status` (enum) | `active` × 3 (enum also allows `returned`) |
| `fleet_vehicles.status` (enum) | `available` × 2, `maintenance` × 1 (enum also allows `in_use`, `retired`) |
| `fleet_vehicle_documents.status` (enum) | `active` × 6 (enum also allows `expired`, `replaced`) |
| `people_contracts.status` | `signed` × 2, `draft` × 1, `void` × 1 |
| `people_documents.status` | `verified` × 21, `uploaded` × 7, `pending` × 3 |
| `payroll_runs.status` | `draft` × 1, `finalized` × 1, `void` × 1 |
| `invoice_runs.payment_status` | `unpaid` × 10 |
| `accounting_export_jobs.push_status` | `skipped` × 10 |
| `bank_statement_lines.match_status` | `unmatched` × 10 |
| `compliance_checks.status` | `missing` × 7, `valid` × 4 |
| `compliance_checks.registry_status` | `unchecked` × 11 |
| `onboarding_assignments.status` | `pending` × 1, `in_progress` × 1, `completed` × 1 |
| `onboarding_assignment_tasks.status` | `done` × 6, `pending` × 5 |
| `site_health_snapshots.status` | `ok` × 48 |
| `tracking_sessions.status` | `ended` × 1 |
| `transport_trips.status` (enum) | `planned` × 2, `in_progress` × 2 (enum also allows `completed`, `cancelled`) |
| `visitor_logs.status` (enum) | `on_site` × 2, `checked_out` × 2 (enum also allows `pre_registered`, `cancelled`, `no_show`) |
| `visitor_pre_registrations.status` (enum) | `scheduled` × 2 (enum also allows `arrived`, `cancelled`, `expired`) |
| `visitor_badge_jobs.status` (enum) | `queued` × 1 (enum also allows `sent`, `printed`, `failed`) |
| `worker_feedback.status` (enum) | `open` × 4 (enum also allows `reviewed`, `dismissed`) |
| `worker_reward_claims.status` (enum) | `pending` × 10 (enum also allows `approved`, `rejected`, `fulfilled`) |
| `feedback_rating_links.status` (enum) | `active` × 2 (enum also allows `revoked`, `exhausted`, `expired`) |
| `notification_outbox.status` | `failed` × 12 |

## 4. Status columns whose only values are synthetic placeholders

The following 16 status columns contain **only** the literal values
`synthetic_01` … `synthetic_10` (× 1 each). No business meaning can be derived from
them; they are placeholders in the test data.

`accounting_connections.status`, `accounting_export_jobs.status`,
`compliance_overrides.status`, `credit_notes.status`, `inbox_messages.status`,
`inbox_threads.status`, `invoice_runs.status`, `leave_approval_steps.status`,
`patrol_runs.status`, `report_jobs.status`, `shift_bids.status`,
`shift_swap_approval_steps.status`, `shift_swap_requests.status`,
`site_documents.status`, `site_incidents.status`, `sos_incidents.status`

---

## 5. Candidate business definitions (ALL INFERRED-UNAPPROVED)

### 5.1 Guard (person)
- **Candidate:** a row in `users` with `role_id = 3` (`roles.role_code = 'guard'`, `roles.name = 'Guard'`).
- **Evidence:** exactly 2 such users (user_id 3 and 4); both also have
  `designation = 'Guard'` and `department = 'Field ops'`. In this dataset the
  role-based and designation-based signals coincide exactly.
- **Not yet known:** which signal is authoritative if they diverge in real data (Open Question Q7).

### 5.2 Active guard — CONFIRMED (owner, 2026-11-30)
- **Owner's definitions:** `users.status` (1/0) states whether the employee is
  still with the company — **1 = active / still employed, 0 = has left**.
  `users.employment_status` states the current employment stage —
  `probation` or `active` — i.e. how the person is currently working; it does
  NOT override `users.status`.
- **Definition:** guard (per 5.1) with `users.status = 1`.
  → In current data: **1 active guard** (user_id 3 only).
- **Data inconsistency noted:** user_id 4 has `users.status = 0` (has left) but
  `employment_status = 'active'`. Per the owner's definitions the status=0
  governs: user_id 4 is a former employee, and the `employment_status` value is
  stale. He does NOT count as an active guard.

### 5.3 Deployed guard
- **Candidate:** a guard with a row in `shift_assignments` where
  `shift_assignments.status = 'deployed'`.
- **Evidence:** `deployed` is the only value present in `shift_assignments.status`
  (× 2: user_id 3 → shift 1, user_id 4 → shift 2). No other deployment table or
  status value exists in the schema.
- **Complications:**
  - One of the two deployed assignments belongs to user_id 4, whose `users.status = 0`.
    **RESOLVED (owner definitions, 2026-11-30):** status=0 means the employee has
    left, so he does NOT count as deployed. Deployed (active) guards = deployed
    assignments joined to users with `users.status = 1` → **1** in current data
    (raw assignment rows: 2).
  - `shift_assignments` has **no date columns**; any time semantics ("deployed now"
    vs "deployed ever") can only come from the linked `shifts.starts_at` / `ends_at` (Q3).

### 5.4 Active site
- **Candidate:** `sites.status = 'open'`.
- **Evidence:** all 3 sites have `status = 'open'`; the column is `varchar(20)`, not
  numeric, so rule C2 does not apply to it. No other value (e.g. `closed`) occurs in
  the data, so the "inactive site" side of the definition has no evidence (Q5).

### 5.5 Active customer
- **Candidate:** `customers.status = 1` (direct application of CONFIRMED rule C2).
- **Evidence:** all 3 customers have `status = 1`.

### 5.6 Present / on-duty (attendance)
- **No candidate proposed.** `attendance_records.status` takes `approved`, `closed`,
  `open`, `rejected`; which of these mean "present on duty" is a business decision (Q8).

### 5.7 Available guard
- **No candidate proposed.** The schema has no availability column or roster-free
  signal from which "available" could be derived without inventing rules (Q9).

---

## 6. Open Questions (for owner confirmation)

- **Q1 — RESOLVED (owner, 2026-11-30):** `users.status` governs: 1 = still
  employed/active, 0 = has left. `employment_status` is only the employment
  stage (probation/active). See §5.2.
- **Q2 — RESOLVED (owner, 2026-11-30):** a guard with `users.status = 0` (has
  left) does NOT count as deployed even if a `shift_assignments` row exists.
  See §5.3.
- **Q3 — Deployment time semantics:** `shift_assignments` has no dates. Should
  "deployed" mean *has a deployed assignment at any time*, or *deployed within the
  linked shift's `starts_at`–`ends_at` window*, or *deployed today*?
- **Q4 — RESOLVED (owner, 2026-11-30):** `employment_status` describes the
  working stage; `probation` is a working employee (still employed, provided
  `users.status = 1`). Probation therefore counts as employed/working for
  headcount; it is distinct from the confirmed-active stage only when a
  question asks about stage specifically.
- **Q5 — Site status vocabulary:** only `open` occurs in `sites.status`. What values
  indicate a closed/inactive site in real data?
- **Q6 — Synthetic status vocabularies:** the 16 columns in §4 contain only
  `synthetic_XX` placeholders (including incident, invoice and shift-bid statuses).
  Their real value sets and meanings are needed before those modules can be queried
  by status.
- **Q7 — Guard identity:** is a guard defined by `role_id = 3`, by
  `designation = 'Guard'`, or by both together, when the signals diverge?
- **Q8 — Attendance semantics:** which `attendance_records.status` values
  (`approved` / `closed` / `open` / `rejected`) count as present/on-duty, and is
  `work_date` or `clock_in_at` the authoritative date for attendance questions?
- **Q9 — "Available guard":** no availability signal exists in the schema. How should
  availability be defined (e.g. active guard with no overlapping shift assignment)?
  Any such rule needs owner approval before use.
- **Q10 — Lucid documents scope:** `lucid_documents` / `lucid_chunks` contain
  unrelated sample texts (novel excerpts, lecture notes, appliance manuals), not
  company policies. Are they placeholders to be replaced by real company documents
  for the RAG module, or in scope as-is?
- **Q11 — User-device status:** the single `user_devices` row has `status = 0`.
  Under C2 that reads as blocked/inactive — is that the intended reading for devices?

---

*End of draft. No item in §5–§6 may be promoted into the semantic layer until the
owner approves it (spec §5.2/§5.4).*
