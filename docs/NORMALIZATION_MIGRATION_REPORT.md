# CIMS 2.0 — Normalization Migration Report (`20261206_0009`)

## 1. Expand-and-Contract Execution Sequence
1. Backfilled missing `users.department_id`, `assets.asset_type_id`, `assets.department_id`, `asset_network_addresses`, `analyst_expertise` (using `NULL` for unverified proficiency/experience), `incident_assignment.role_id`, and `incidents.sla_policy_id`.
2. Enforced `NOT NULL` on `assets.asset_type_id`, `assets.department_id`, `incident_assignment.role_id`, and `incidents.sla_policy_id`.
3. Created partial unique indexes `uq_asset_primary_active_ip`, `uq_active_network_ip`, and `uq_sla_policy_one_active_per_severity`.
4. Replaced legacy `uq_incident_one_active_primary_analyst` with trigger `trg_enforce_single_primary_analyst`, added `trg_validate_incident_sla_policy`, and removed obsolete `trg_sync_analyst_workload`.
5. Rebuilt all dependent SQL views (`v_active_assignments`, `v_analyst_performance`, `v_analyst_workload`, `v_asset_risk_profile`, `v_department_risk_summary`, `v_incident_overview`, `v_incident_resolution_metrics`, `v_sla_breach_report`) and stored functions (`sp_assign_incident`, `sp_reassign_incident`).
6. Dropped all 9 redundant legacy columns.

## 2. Migration Test Results
- **Scenario A (Fresh Empty DB `cims_norm_fresh_test`):** `alembic upgrade head` (`20261122_0001` → `20261206_0009`) succeeded cleanly.
- **Scenario B (Populated `0008` Clone `cims_norm_upgrade_test`):** `pg_dump` of operational `cims` DB upgraded cleanly from `20261206_0008` to `20261206_0009 (head)` with 100% row preservation.
- **Downgrade Limitation:** `20261206_0009` is an irreversible contraction migration (`downgrade()` raises `NotImplementedError`; restore from backup if rollback is required).
