# CIMS 2.0 — Dependency Preservation Analysis

A decomposition preserves dependencies if `(F1 ∪ F2 ∪ ... ∪ Fn)+ = F+`.

1. **BCNF Decompositions (`users`/`departments`, `assets`/`asset_types`/`departments`, `incident_assignment`/`assignment_roles`, `analysts`/`analyst_expertise`/`expertise`):**
   - Every FD in `Fc` projects cleanly onto a single relation and is enforced natively via `PRIMARY KEY`, `UNIQUE`, and `FOREIGN KEY` constraints. **100% dependency-preserving.**
2. **3NF Trade-off on `incidents` (`severity_id` & `sla_policy_id`):**
   - `incidents` stores both `severity_id` (current severity) and `sla_policy_id` (historical SLA version).
   - Because `sla_policy_id -> severity_id` spans `sla_policies` and `incidents`, `incidents` is kept in **3NF** rather than dropping `severity_id`, and cross-table consistency is enforced via `trg_validate_incident_sla_policy`.
