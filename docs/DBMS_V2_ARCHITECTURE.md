# CIMS 2.0 — Intelligent Cybersecurity Incident Management and Hybrid Database Analytics Platform

## 1. Architectural Overview

CIMS 2.0 extends the original CIMS platform into a database-centric hybrid architecture:

- **PostgreSQL 16 (Authoritative Relational Engine)**: 22 application tables, 11 SQL views, 12 PL/pgSQL functions (6 `sp_*` operations and 6 `fn_*` helpers and trigger functions), 5 enforcement triggers, Row-Level Security (`p_incidents_rbac`), least-privilege DB roles (`cims_app`, `cims_readonly`, `cims_auditor`, `cims_reporting`), `pg_trgm` GIN indexes, `INET` network types, and a transactional `event_outbox`.
- **MongoDB 8.0 (Security Telemetry Document Store)**: `cims_logs.security_logs` protected by collection-level `$jsonSchema` validation (`validationLevel="moderate"`), unique `log_id` index, compound `(incident_id, timestamp)` index, and `$text` full-text index (`ix_security_logs_text`).
- **FastAPI Backend + React 18 / Vite 6 SOC Console**: Includes the **Database Intelligence Lab** (`/db-lab`), **Read-Only SQL Console** (`/sql-console`), and **Intelligent Analyst Assignment** (`/assignments/recommend/{incident_id}`).

---

## 2. Complete DBMS Syllabus Mapping

| Syllabus Topic | CIMS 2.0 Implementation / Demonstration |
|---|---|
| Database & Three-Schema Architecture | External (Views + React UI), Conceptual (22 SQLAlchemy/PostgreSQL tables), Internal (B-Tree, GIN `pg_trgm`, Partial Indexes, TOAST/JSON) |
| Data Independence | Logical independence via `v_incident_overview`, `v_analyst_workload`, `v_sla_breach_report`; physical independence via indexes without API changes |
| ER Modeling & Cardinality | `1:0..1` (`users -> analysts`), `1:N` (`incidents -> actions`, `severity -> sla_policies`), `M:N` (`incident_assets`, `incident_assignment`, `incident_threat_actors`, `analyst_expertise`) |
| Normalization (UNF -> BCNF) | 22 tables: 20 in BCNF, and 2 that keep documented redundancy (`incidents`, `audit_checkpoints`). Decomposition added `departments`, `expertise`, `analyst_expertise`, `asset_types`, `assignment_roles`, `sla_policies`, `asset_network_addresses` |
| DDL, DML, DQL, DCL, TCL | Alembic migrations (DDL), FastAPI/SPs (DML), SQL Console & Lab (DQL), `GRANT`/`REVOKE`/`CREATE ROLE` (DCL), `BEGIN`/`SAVEPOINT`/`ROLLBACK` Lab (TCL) |
| Joins & Subqueries | `INNER`, `LEFT` (`v_analyst_workload`), `EXISTS`/`NOT EXISTS`, `INTERSECT`, `WITH RECURSIVE` CTEs in [db_lab.py](../backend/app/routers/db_lab.py) |
| Views & Stored Functions/Triggers | 11 views, 6 `sp_*` functions, `fn_incident_sla_breached`, `trg_audit_logs_immutable`, `trg_validate_incident_transition`, `trg_validate_analyst_role`, `trg_enforce_single_primary_analyst`, `trg_validate_incident_sla_policy` |
| Indexing & Query Optimization | B-Tree FK/composite indexes, partial unique indexes (`WHERE ended_at IS NULL`), `pg_trgm` GIN indexes, `EXPLAIN (ANALYZE, BUFFERS)` profiler |
| ACID, Concurrency & Locking | `SELECT ... FOR UPDATE`, deterministic `user_id` lock ordering, `pg_advisory_xact_lock`, two-session locking simulator, and a write-skew demonstration at `READ COMMITTED`, `REPEATABLE READ` and `SERIALIZABLE` |
| Database Authorization & RLS | `cims_app`, `cims_readonly`, `cims_auditor`, `cims_reporting`, `p_incidents_rbac` RLS policy on `incidents`; see section 3 |
| Hybrid NoSQL & Eventual Consistency | Transactional `event_outbox` with idempotent MongoDB upserts and exponential backoff (explicitly documented as eventual consistency, not distributed 2PC) |
| Backup & Recovery | [scripts/backup_databases.py](../scripts/backup_databases.py) (`pg_dump` + `mongodump` + SHA-256 `manifest.json`) |

---

## 3. How Database Authorization Is Enforced

Migration `20261227_0010` and `scripts/init_db.py` separate three database logins:

| Login | Inherits | Used by | Limits |
|---|---|---|---|
| `cims` (`DATABASE_URL`) | Schema owner | Migrations, seeding | None. The API never uses it. |
| `cims_app_login` (`APP_DATABASE_URL`) | `cims_app` | FastAPI | Subject to RLS; cannot change or delete `audit_logs` rows |
| `cims_readonly_login` (`READONLY_DATABASE_URL`) | `cims_readonly` | SQL console | `SELECT` only, with no access to `users.password_hash` |

- **Identity:** after JWT validation, the API sets `app.current_user_role` and `app.current_user_id` for the transaction. They are transaction-local, so a pooled connection cannot pass one user's identity to the next, and they are set again after each commit.
- **Fail closed:** with no identity set, `p_incidents_rbac` matches no rows.
- **Views:** every view uses `security_invoker = true`. Without it, a view runs with its owner's rights and bypasses RLS.
- **Console:** `SELECT row_to_json(u) FROM users u` and `SELECT pg_read_file(...)` are refused by PostgreSQL itself. `SELECT * FROM users` is refused too, so name the columns instead.
- **Scope:** RLS covers `incidents` and the views built on it. Other tables, such as `actions` and `audit_logs`, still rely on the API's own checks. RLS guards against a missing filter in API code; it does not stop someone who can already run arbitrary SQL as `cims_app_login`, because they could set the identity themselves.

`backend/tests/test_rls_enforcement.py` checks these rules in a temporary database.
