# CIMS 2.0 Stored Procedures, Triggers & SQL Views

## 1. Stored Transactional Operations (PL/pgSQL Functions)

| Name | Parameters | Purpose |
|---|---|---|
| `sp_assign_incident` | `(p_incident_id, p_analyst_id, p_assigned_by, p_role)` | Locks incident & analyst, creates assignment, transitions `Open -> Assigned`, logs status history. |
| `sp_reassign_incident` | `(p_assignment_id, p_new_analyst_id, p_performed_by, p_role)` | Ends prior assignment and creates replacement assignment atomically. |
| `sp_unassign_incident` | `(p_assignment_id, p_performed_by)` | Sets `ended_at` and `ended_by` on an active assignment. |
| `sp_resolve_incident` | `(p_incident_id, p_performed_by, p_reason)` | Marks incident `Resolved`, sets `resolved_date`, closes active assignments, logs status history. |
| `sp_escalate_incident` | `(p_incident_id, p_new_severity_id, p_performed_by)` | Updates severity & active `sla_policy_id` and records escalation action. |
| `sp_archive_incident` | `(p_incident_id, p_performed_by)` | Sets `archived_at` / `archived_by` on `Closed` incidents only. |
| `fn_incident_sla_breached` | `(p_incident_id)` | Returns `BOOLEAN` indicating whether response or resolution SLA is breached. |

## 2. Database Triggers

| Trigger | Table | Timing & Event | Purpose |
|---|---|---|---|
| `trg_audit_logs_immutable` | `audit_logs` | `BEFORE UPDATE OR DELETE` (ROW) | Enforces append-only immutability by raising an exception on mutation attempts. |
| `trg_validate_incident_transition` | `incidents` | `BEFORE UPDATE OF status` (ROW) | Enforces 6-stage state machine, assignment prerequisite for `Assigned`, and `resolved_date` on `Resolved`. |
| `trg_validate_analyst_role` | `analysts` | `BEFORE INSERT OR UPDATE` (ROW) | Ensures only users with `role = 'ANALYST'` can hold an analyst profile. |
| `trg_enforce_single_primary_analyst` | `incident_assignment` | `BEFORE INSERT OR UPDATE OF incident_id, role_id, ended_at` (ROW) | Locks the incident and rejects a second active Primary Analyst. |
| `trg_validate_incident_sla_policy` | `incidents` | `BEFORE INSERT OR UPDATE OF severity_id, sla_policy_id` (ROW) | Rejects an SLA policy that belongs to a different severity. |

Each trigger calls its own `fn_*` function, so the schema has 12 functions in total: the 7 above and these 5. Migration `20261206_0009` removed `trg_sync_analyst_workload`, because workload is now derived by `v_analyst_workload`.

## 3. SQL Views (11 Total)

All views use `security_invoker = true`, so they apply the caller's privileges and row-level security.

1. `v_incident_overview`
2. `v_active_assignments`
3. `v_sla_breach_report`
4. `v_analyst_workload`
5. `v_sla_policy_history`
6. `v_department_risk_summary`
7. `v_incident_resolution_metrics`
8. `v_asset_risk_profile`
9. `v_threat_actor_statistics`
10. `v_incident_status_timeline`
11. `v_analyst_performance`
