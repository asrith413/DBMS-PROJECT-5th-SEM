# CIMS 2.0 — Complete Functional Dependencies Catalog

All functional dependencies (FDs) below are derived from the documented business assumptions in `docs/NORMALIZATION_AUDIT.md` and enforced in PostgreSQL 16 (`20261206_0009`).

1. **`users`**: `user_id -> name, email, password_hash, role, department_id, created_at`; `email -> user_id, name, password_hash, role, department_id, created_at`
2. **`departments`**: `department_id -> department_name, description, created_at`; `department_name -> department_id, description, created_at`
3. **`analysts`**: `user_id -> user_id` (all-key subtype of `users`)
4. **`expertise`**: `expertise_id -> expertise_name, description`; `expertise_name -> expertise_id, description`
5. **`analyst_expertise`**: `(analyst_id, expertise_id) -> proficiency_level, years_of_experience`
6. **`incidents`**: `incident_id -> title, description, type_id, severity_id, sla_policy_id, reported_by, status, reported_date, first_response_at, resolved_date, archived_at, archived_by`; transitive `sla_policy_id -> severity_id` (deliberate; enforced via `trg_validate_incident_sla_policy`)
7. **`incident_types`**: `type_id -> name, description`; `name -> type_id, description`
8. **`severity`**: `severity_id -> level`; `level -> severity_id`
9. **`sla_policies`**: `policy_id -> severity_id, version, response_hours, resolution_hours, effective_from, effective_until, created_by, created_at`; `(severity_id, version) -> policy_id, response_hours, resolution_hours, effective_from, effective_until, created_by, created_at`
10. **`incident_status_history`**: `history_id -> incident_id, old_status, new_status, changed_by, reason, changed_at`
11. **`assets`**: `asset_id -> name, asset_type_id, department_id`
12. **`asset_types`**: `asset_type_id -> type_name, description`; `type_name -> asset_type_id, description`
13. **`asset_network_addresses`**: `address_id -> asset_id, ip_address, interface_name, is_primary, assigned_from, assigned_until`
14. **`incident_assets`**: `(incident_id, asset_id) -> impact_type`
15. **`incident_assignment`**: `assignment_id -> incident_id, analyst_id, assigned_date, role_id, ended_at, ended_by`
16. **`assignment_roles`**: `role_id -> role_name, description`; `role_name -> role_id, description`
17. **`actions`**: `action_id -> incident_id, performed_by, description, action_date`
18. **`threat_actors`**: `actor_id -> alias, description`; `alias -> actor_id, description`
19. **`incident_threat_actors`**: `(incident_id, actor_id) -> (incident_id, actor_id)` (all-key)
20. **`audit_logs`**: `log_id -> incident_id, performed_by, action_type, action_data, hash, prev_hash, timestamp`; `hash -> log_id`; `prev_hash -> log_id`
21. **`audit_checkpoints`**: `checkpoint_id -> last_log_id, records_count, chain_head_hash, checkpoint_signature, created_by, created_at`; transitive `last_log_id -> records_count, chain_head_hash` (deliberate; holds because `audit_logs` is append-only)
22. **`event_outbox`**: `event_id -> aggregate_type, aggregate_id, event_type, payload, idempotency_key, status, retry_count, next_retry_at, created_at, processed_at, last_error`; `idempotency_key -> event_id`
