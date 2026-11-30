# Schema Inventory — `a_ashfaque` (restored dev copy `a_ashfaque_dev`)

Generated from `information_schema` of the restored isolated copy. **101 tables, 160 foreign-key constraints, 1,357 rows in total** (exact `COUNT(*)` per table). Tables are grouped into business modules below. Row counts and purposes are factual; the module grouping is an organizational aid, not a business definition. Full machine-readable detail (columns, keys, FKs, indexes, sensitive-column flags) is in `schema_catalog.json`.

## HR & People — 13 tables, 110 rows

| Table | Rows | Purpose (from table comment) |
|---|---:|---|
| `users` | 7 | Stores users records; each row represents one users entry identified by user_id |
| `user_devices` | 1 | Stores user devices records; each row represents one user devices entry identified by user_device_id |
| `user_notification_preferences` | 15 | Stores user notification preferences records; each row represents one user notification preferences entry identified by user_notification_preference_id |
| `user_sites` | 10 | Stores user sites records; each row represents one user sites entry identified by user_site_id |
| `user_status_history` | 10 | Stores user status history records; each row represents one user status history entry identified by user_status_history_id |
| `people_contracts` | 4 | Stores people contracts records; each row represents one people contracts entry identified by people_contract_id |
| `people_documents` | 31 | Stores people documents records; each row represents one people documents entry identified by people_document_id |
| `applicants` | 6 | Stores applicants records; each row represents one applicants entry identified by applicant_id |
| `interviews` | 3 | Stores interviews records; each row represents one interviews entry identified by interview_id |
| `onboarding_assignments` | 3 | Stores onboarding assignments records; each row represents one onboarding assignments entry identified by onboarding_assignment_id |
| `onboarding_assignment_tasks` | 11 | Stores onboarding assignment tasks records; each row represents one onboarding assignment tasks entry identified by onboarding_assignment_task_id |
| `onboarding_templates` | 2 | Stores onboarding templates records; each row represents one onboarding templates entry identified by onboarding_template_id |
| `onboarding_template_tasks` | 7 | Stores onboarding template tasks records; each row represents one onboarding template tasks entry identified by onboarding_template_task_id |

## Sites & Customers — 5 tables, 67 rows

| Table | Rows | Purpose (from table comment) |
|---|---:|---|
| `sites` | 3 | Stores sites records; each row represents one sites entry identified by site_id |
| `site_documents` | 10 | Stores site documents records; each row represents one site documents entry identified by site_document_id |
| `site_health_snapshots` | 48 | Stores site health snapshots records; each row represents one site health snapshots entry identified by site_health_snapshot_id |
| `customers` | 3 | Stores customers records; each row represents one customers entry identified by customer_id |
| `vendors` | 3 | Stores vendors records; each row represents one vendors entry identified by vendor_id |

## Shifts & Rostering — 6 tables, 36 rows

| Table | Rows | Purpose (from table comment) |
|---|---:|---|
| `shifts` | 3 | Stores shifts records; each row represents one shifts entry identified by shift_id |
| `shift_assignments` | 2 | Stores shift assignments records; each row represents one shift assignments entry identified by shift_assignment_id |
| `shift_bids` | 10 | Stores shift bids records; each row represents one shift bids entry identified by shift_bid_id |
| `shift_swap_approval_policies` | 1 | Stores shift swap approval policies records; each row represents one shift swap approval policies entry identified by shift_swap_approval_policy_id |
| `shift_swap_approval_steps` | 10 | Stores shift swap approval steps records; each row represents one shift swap approval steps entry identified by shift_swap_approval_step_id |
| `shift_swap_requests` | 10 | Stores shift swap requests records; each row represents one shift swap requests entry identified by shift_swap_request_id |

## Attendance & Tracking — 4 tables, 26 rows

| Table | Rows | Purpose (from table comment) |
|---|---:|---|
| `attendance_records` | 14 | Stores attendance records records; each row represents one attendance records entry identified by attendance_record_id |
| `tracking_sessions` | 1 | Stores tracking sessions records; each row represents one tracking sessions entry identified by tracking_session_id |
| `worker_locations_current` | 1 | Stores worker locations current records; each row represents one worker locations current entry identified by user_id |
| `worker_location_history` | 10 | Stores worker location history records; each row represents one worker location history entry identified by worker_location_history_id |

## Leave — 5 tables, 31 rows

| Table | Rows | Purpose (from table comment) |
|---|---:|---|
| `leave_approval_policies` | 2 | Stores leave approval policies records; each row represents one leave approval policies entry identified by leave_approval_policy_id |
| `leave_approval_steps` | 10 | Stores leave approval steps records; each row represents one leave approval steps entry identified by leave_approval_step_id |
| `leave_balances` | 12 | Stores leave balances records; each row represents one leave balances entry identified by leave_balance_id |
| `leave_requests` | 4 | Stores leave requests records; each row represents one leave requests entry identified by leave_request_id |
| `leave_types` | 3 | Stores leave types records; each row represents one leave types entry identified by leave_type_id |

## Payroll, Billing & Finance — 13 tables, 110 rows

| Table | Rows | Purpose (from table comment) |
|---|---:|---|
| `payroll_runs` | 3 | Stores payroll runs records; each row represents one payroll runs entry identified by payroll_run_id |
| `payroll_lines` | 5 | Stores payroll lines records; each row represents one payroll lines entry identified by payroll_line_id |
| `invoice_runs` | 10 | Stores invoice runs records; each row represents one invoice runs entry identified by invoice_run_id |
| `invoice_lines` | 10 | Stores invoice lines records; each row represents one invoice lines entry identified by invoice_line_id |
| `invoice_payments` | 10 | Stores invoice payments records; each row represents one invoice payments entry identified by invoice_payment_id |
| `credit_notes` | 10 | Stores credit notes records; each row represents one credit notes entry identified by credit_note_id |
| `credit_note_lines` | 10 | Stores credit note lines records; each row represents one credit note lines entry identified by credit_note_line_id |
| `bank_accounts` | 10 | Stores bank accounts records; each row represents one bank accounts entry identified by bank_account_id |
| `bank_statement_imports` | 10 | Stores bank statement imports records; each row represents one bank statement imports entry identified by bank_statement_import_id |
| `bank_statement_lines` | 10 | Stores bank statement lines records; each row represents one bank statement lines entry identified by bank_statement_line_id |
| `accounting_connections` | 10 | Stores accounting connections records; each row represents one accounting connections entry identified by accounting_connection_id |
| `accounting_export_jobs` | 10 | Stores accounting export jobs records; each row represents one accounting export jobs entry identified by accounting_export_job_id |
| `tax_codes` | 2 | Stores tax codes records; each row represents one tax codes entry identified by tax_code_id |

## Patrol — 6 tables, 26 rows

| Table | Rows | Purpose (from table comment) |
|---|---:|---|
| `patrol_assignments` | 1 | Stores patrol assignments records; each row represents one patrol assignments entry identified by patrol_assignment_id |
| `patrol_checkpoints` | 2 | Stores patrol checkpoints records; each row represents one patrol checkpoints entry identified by patrol_checkpoint_id |
| `patrol_runs` | 10 | Stores patrol runs records; each row represents one patrol runs entry identified by patrol_run_id |
| `patrol_scans` | 10 | Stores patrol scans records; each row represents one patrol scans entry identified by patrol_scan_id |
| `patrol_sequences` | 1 | Stores patrol sequences records; each row represents one patrol sequences entry identified by patrol_sequence_id |
| `patrol_sequence_steps` | 2 | Stores patrol sequence steps records; each row represents one patrol sequence steps entry identified by patrol_sequence_step_id |

## Fleet & Transport — 7 tables, 32 rows

| Table | Rows | Purpose (from table comment) |
|---|---:|---|
| `fleet_vehicles` | 3 | Stores fleet vehicles records; each row represents one fleet vehicles entry identified by fleet_vehicle_id |
| `fleet_vehicle_documents` | 6 | Stores fleet vehicle documents records; each row represents one fleet vehicle documents entry identified by fleet_vehicle_document_id |
| `fleet_fuel_logs` | 3 | Stores fleet fuel logs records; each row represents one fleet fuel logs entry identified by fleet_fuel_log_id |
| `fleet_locations_current` | 3 | Stores fleet locations current records; each row represents one fleet locations current entry identified by fleet_vehicle_id |
| `fleet_location_history` | 10 | Stores fleet location history records; each row represents one fleet location history entry identified by fleet_location_history_id |
| `fleet_mileage_logs` | 3 | Stores fleet mileage logs records; each row represents one fleet mileage logs entry identified by fleet_mileage_log_id |
| `transport_trips` | 4 | Stores transport trips records; each row represents one transport trips entry identified by transport_trip_id |

## Visitors — 4 tables, 13 rows

| Table | Rows | Purpose (from table comment) |
|---|---:|---|
| `visitor_pre_registrations` | 2 | Stores visitor pre registrations records; each row represents one visitor pre registrations entry identified by visitor_pre_registration_id |
| `visitor_logs` | 4 | Stores visitor logs records; each row represents one visitor logs entry identified by visitor_log_id |
| `visitor_events` | 6 | Stores visitor events records; each row represents one visitor events entry identified by visitor_event_id |
| `visitor_badge_jobs` | 1 | Stores visitor badge jobs records; each row represents one visitor badge jobs entry identified by visitor_badge_job_id |

## Incidents & SOS — 5 tables, 50 rows

| Table | Rows | Purpose (from table comment) |
|---|---:|---|
| `site_incidents` | 10 | Stores site incidents records; each row represents one site incidents entry identified by site_incident_id |
| `site_incident_events` | 10 | Stores site incident events records; each row represents one site incident events entry identified by site_incident_event_id |
| `site_incident_attachments` | 10 | Stores site incident attachments records; each row represents one site incident attachments entry identified by site_incident_attachment_id |
| `sos_incidents` | 10 | Stores sos incidents records; each row represents one sos incidents entry identified by sos_incident_id |
| `sos_incident_events` | 10 | Stores sos incident events records; each row represents one sos incident events entry identified by sos_incident_event_id |

## Compliance — 3 tables, 31 rows

| Table | Rows | Purpose (from table comment) |
|---|---:|---|
| `compliance_checks` | 11 | Stores compliance checks records; each row represents one compliance checks entry identified by compliance_check_id |
| `compliance_overrides` | 10 | Stores compliance overrides records; each row represents one compliance overrides entry identified by compliance_override_id |
| `compliance_override_logs` | 10 | Stores compliance override logs records; each row represents one compliance override logs entry identified by compliance_override_log_id |

## Assets — 3 tables, 14 rows

| Table | Rows | Purpose (from table comment) |
|---|---:|---|
| `assets` | 8 | Stores assets records; each row represents one assets entry identified by asset_id |
| `asset_assignments` | 3 | Stores asset assignments records; each row represents one asset assignments entry identified by asset_assignment_id |
| `asset_events` | 3 | Stores asset events records; each row represents one asset events entry identified by asset_event_id |

## Reports & BI — 5 tables, 50 rows

| Table | Rows | Purpose (from table comment) |
|---|---:|---|
| `report_bi_destinations` | 10 | Stores report bi destinations records; each row represents one report bi destinations entry identified by report_bi_destination_id |
| `report_custom_definitions` | 10 | Stores report custom definitions records; each row represents one report custom definitions entry identified by report_custom_definition_id |
| `report_jobs` | 10 | Stores report jobs records; each row represents one report jobs entry identified by report_job_id |
| `report_saved_views` | 10 | Stores report saved views records; each row represents one report saved views entry identified by report_saved_view_id |
| `report_schedules` | 10 | Stores report schedules records; each row represents one report schedules entry identified by report_schedule_id |

## System, Permissions & Settings — 9 tables, 644 rows

| Table | Rows | Purpose (from table comment) |
|---|---:|---|
| `roles` | 7 | Stores roles records; each row represents one roles entry identified by role_id |
| `permissions` | 115 | Stores permissions records; each row represents one permissions entry identified by permission_id |
| `role_permissions` | 374 | Stores role permissions records; each row represents one role permissions entry |
| `user_permissions` | 1 | Stores user permissions records; each row represents one user permissions entry |
| `permission_change_logs` | 8 | Stores permission change logs records; each row represents one permission change logs entry identified by permission_change_log_id |
| `password_reset_tokens` | 10 | Stores password reset tokens records; each row represents one password reset tokens entry identified by password_reset_token_id |
| `portal_access_logs` | 13 | Stores portal access logs records; each row represents one portal access logs entry identified by portal_access_log_id |
| `schema_migrations` | 115 | Stores schema migrations records; each row represents one schema migrations entry identified by filename |
| `tenant_settings` | 1 | Stores tenant settings records; each row represents one tenant settings entry identified by tenant_settings_id |

## Worker Engagement (badges, rewards, feedback) — 8 tables, 37 rows

| Table | Rows | Purpose (from table comment) |
|---|---:|---|
| `worker_badge_definitions` | 3 | Stores worker badge definitions records; each row represents one worker badge definitions entry identified by worker_badge_definition_id |
| `worker_badge_awards` | 1 | Stores worker badge awards records; each row represents one worker badge awards entry identified by worker_badge_award_id |
| `worker_rewards` | 3 | Stores worker rewards records; each row represents one worker rewards entry identified by worker_reward_id |
| `worker_reward_claims` | 10 | Stores worker reward claims records; each row represents one worker reward claims entry identified by worker_reward_claim_id |
| `worker_points_ledger` | 4 | Stores worker points ledger records; each row represents one worker points ledger entry identified by worker_points_ledger_id |
| `worker_performance_daily` | 10 | Stores worker performance daily records; each row represents one worker performance daily entry identified by worker_performance_daily_id |
| `worker_feedback` | 4 | Stores worker feedback records; each row represents one worker feedback entry identified by worker_feedback_id |
| `feedback_rating_links` | 2 | Stores feedback rating links records; each row represents one feedback rating links entry identified by feedback_rating_link_id |

## Inbox & Notifications — 3 tables, 32 rows

| Table | Rows | Purpose (from table comment) |
|---|---:|---|
| `inbox_threads` | 10 | Stores inbox threads records; each row represents one inbox threads entry identified by inbox_thread_id |
| `inbox_messages` | 10 | Stores inbox messages records; each row represents one inbox messages entry identified by inbox_message_id |
| `notification_outbox` | 12 | Stores notification outbox records; each row represents one notification outbox entry identified by notification_outbox_id |

## Documents (Lucid) — 2 tables, 48 rows

| Table | Rows | Purpose (from table comment) |
|---|---:|---|
| `lucid_documents` | 8 | — |
| `lucid_chunks` | 40 | — |

**Grand total: 1357 rows across 101 tables.**
