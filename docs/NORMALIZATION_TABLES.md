# CIMS 2.0 — Normalized Tables Summary

All 22 PostgreSQL tables are categorized below by normalization status after migration `20261206_0009`:

- **20 BCNF Relations:** `users`, `departments`, `analysts`, `expertise`, `analyst_expertise`, `incident_types`, `severity`, `sla_policies`, `incident_status_history`, `assets`, `asset_types`, `asset_network_addresses`, `incident_assets`, `incident_assignment`, `assignment_roles`, `actions`, `threat_actors`, `incident_threat_actors`, `audit_logs` *(with JSON snapshot exception)*, `event_outbox` *(with JSON outbox exception)*.
- **2 2NF Relations (Deliberate):** `incidents` (retains current `severity_id` alongside pinned historical `sla_policy_id`, enforced by `trg_validate_incident_sla_policy`) and `audit_checkpoints` (retains HMAC-signed point-in-time `records_count` and `chain_head_hash`). Each has a transitive dependency, explained in [`docs/NORMALIZATION_EXCEPTIONS.md`](NORMALIZATION_EXCEPTIONS.md).
- **Removed Redundancy:** Every redundant legacy column (`users.department`, `assets.type`, `assets.department`, `assets.ip_address`, `analysts.expertise`, `analysts.workload`, `incident_assignment.role`, `severity.response_sla_hours`, `severity.resolution_sla_hours`) has been removed.

For the complete attribute-level matrix, see [`docs/NORMALIZATION.md`](NORMALIZATION.md) and [`docs/NORMALIZATION_AUDIT.md`](NORMALIZATION_AUDIT.md).
