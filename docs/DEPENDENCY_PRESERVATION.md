# CIMS 2.0 — Dependency Preservation Analysis

A decomposition preserves dependencies if `(F1 ∪ F2 ∪ ... ∪ Fn)+ = F+`.

1. **BCNF Decompositions (`users`/`departments`, `assets`/`asset_types`/`departments`, `incident_assignment`/`assignment_roles`, `analysts`/`analyst_expertise`/`expertise`):**
   - Every FD in `Fc` projects cleanly onto a single relation and is enforced natively via `PRIMARY KEY`, `UNIQUE`, and `FOREIGN KEY` constraints. **100% dependency-preserving.**
2. **Deliberate 2NF on `incidents` (`severity_id` & `sla_policy_id`):**
   - `incidents` stores both `severity_id` (current severity) and `sla_policy_id` (historical SLA version).
   - `sla_policy_id -> severity_id` makes `severity_id` transitively dependent on `incident_id`, so `incidents` is in **2NF**, not 3NF.
   - Dropping `severity_id` would be lossless and dependency-preserving, because `sla_policies` already stores `policy_id -> severity_id`. It is kept to avoid a join in every severity query, and `trg_validate_incident_sla_policy` enforces consistency.
