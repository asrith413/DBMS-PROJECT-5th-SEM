# CIMS 2.0 — Database Design Overview (Normalized)

- **Relational Core (PostgreSQL 16):** 22 normalized tables (`20` in BCNF, `2` deliberately kept in 2NF), `11` SQL views, `5` active triggers (`trg_audit_logs_immutable`, `trg_validate_analyst_role`, `trg_validate_incident_transition`, `trg_enforce_single_primary_analyst`, `trg_validate_incident_sla_policy`), and `10` `sp_*`/`fn_*` PL/pgSQL functions.
- **Document Store (MongoDB 8.0):** `cims_logs.security_logs` with `$jsonSchema` validation and `$text` search index, synchronized reliably from PostgreSQL via `event_outbox`.
- **Security:** PostgreSQL RBAC roles (`cims_app`, `cims_readonly`, `cims_auditor`, `cims_reporting`) and Row-Level Security (`p_incidents_rbac`) plus FastAPI JWT authentication.
