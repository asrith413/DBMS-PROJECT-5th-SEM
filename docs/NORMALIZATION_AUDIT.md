# CIMS 2.0 — Complete 22-Table Relational Normalization Audit

**Branch:** `feature/cims-v2-normalization` (branched from `main` at `10c600e`)  
**Database Engine:** PostgreSQL 16 (`cims`) + MongoDB 8.0 (`cims_logs`)  
**Baseline Verification:** 22 application tables, 11 SQL views, 4 database triggers, 11 `sp_*`/`fn_*` PL/pgSQL functions, 8 Alembic migrations (`20261122_0001` → `20261206_0008`), 83/83 pytest tests passing when `TEST_POSTGRES_URL` & `TEST_MONGODB_URI` are set.

---

## 1. Documented Business Assumptions

Functional dependencies (FDs) in CIMS 2.0 are derived from the following domain rules:

1. **Users & Departments:** Each user has a unique `email` and belongs to at most one organizational department (`department_id`). Department names are unique (`department_name`).
2. **Analysts & Expertise:** Every analyst is a `users` subtype (`analysts.user_id → users.user_id`). An analyst may hold multiple distinct skills (`analyst_expertise`), each with optional `proficiency_level` (1–5 or `NULL` if unverified) and `years_of_experience` (`>= 0` or `NULL` if unverified). Active analyst workload is strictly derived from open assignments on unresolved incidents.
3. **Assets & Network Addresses:** Each asset belongs to one `asset_types` category (`asset_type_id`) and one `departments` owner (`department_id`). An asset may have multiple network interfaces/IP addresses over time (`asset_network_addresses`), with at most one active primary IP (`is_primary = TRUE AND assigned_until IS NULL`).
4. **Incidents, Severity & SLA Policies:** Each incident has one `incident_types` classification (`type_id`), one current `severity` (`severity_id`), one reporter (`reported_by`), and one applicable `sla_policies` version (`sla_policy_id`). Each `sla_policies` row belongs to one `severity_id` and `version`, and at most one policy version per severity is currently active (`effective_until IS NULL`).
5. **Assignments & Roles:** Each assignment links one `incident_id` to one `analyst_id` at `assigned_date` under one normalized `assignment_roles` entry (`role_id`). An analyst can hold at most one active assignment per incident (`ended_at IS NULL`), and an incident can have at most one active `Primary Analyst` assignment.
6. **Audit & Operational Tables:** `audit_logs`, `audit_checkpoints`, `incident_status_history`, and `event_outbox` are append-only / cryptographic / event-sourcing tables whose historical payloads must not be mutated or destructively normalized.

---

## 2. Table-by-Table Normalization Audit (All 22 Tables)

### 1. `users`
- **Attributes & Types:** `user_id` (INT), `name` (VARCHAR(120)), `email` (VARCHAR(255)), `password_hash` (VARCHAR(255)), `role` (VARCHAR/ENUM), `department` (VARCHAR(120) **LEGACY**), `department_id` (INT, FK), `created_at` (TIMESTAMPTZ).
- **Primary Key:** `user_id`
- **Candidate Keys:** `{user_id}`, `{email}`
- **Foreign Keys:** `department_id → departments(department_id)`
- **Prime Attributes:** `user_id`, `email`
- **Non-Prime Attributes:** `name`, `password_hash`, `role`, `department`, `department_id`, `created_at`
- **Functional Dependencies:**
  - `user_id → name, email, password_hash, role, department, department_id, created_at`
  - `email → user_id, name, password_hash, role, department, department_id, created_at`
  - `department_id → department` *(cross-relation/legacy transitive dependency via `departments`)*
- **Partial / Transitive / MVDs:** No partial dependencies (single-attribute CKs). **Transitive/redundant dependency** `user_id → department_id → department`.
- **Anomalies:** Update anomaly if `departments.department_name` changes while `users.department` retains stale text; insertion anomaly if a user is inserted with a `department` string conflicting with `department_id`.
- **Current NF:** **2NF** (violates 3NF due to `department` alongside `department_id`).
- **Target NF:** **BCNF** (after dropping `users.department`).

### 2. `departments`
- **Attributes & Types:** `department_id` (INT), `department_name` (VARCHAR(120)), `description` (TEXT), `created_at` (TIMESTAMPTZ).
- **Primary Key:** `department_id`
- **Candidate Keys:** `{department_id}`, `{department_name}`
- **Foreign Keys:** None
- **Prime Attributes:** `department_id`, `department_name`
- **Non-Prime Attributes:** `description`, `created_at`
- **Functional Dependencies:** `department_id → department_name, description, created_at`; `department_name → department_id, description, created_at`.
- **Partial / Transitive / MVDs:** None.
- **Current NF:** **BCNF** → **Target NF:** **BCNF**.

### 3. `analysts`
- **Attributes & Types:** `user_id` (INT), `expertise` (VARCHAR(255) **LEGACY**), `workload` (INT **LEGACY DERIVED CACHE**).
- **Primary Key:** `user_id`
- **Candidate Keys:** `{user_id}`
- **Foreign Keys:** `user_id → users(user_id)`
- **Prime Attributes:** `user_id`
- **Non-Prime Attributes:** `expertise`, `workload`
- **Functional Dependencies:** `user_id → expertise, workload`.
- **Redundancy & Anomalies:** `expertise` duplicates the normalized M:N relation `analyst_expertise` (1NF/repeating-group risk for multi-skill analysts). `workload` duplicates `COUNT(*)` over active unresolved `incident_assignment` rows (cross-relation consistency anomaly if triggers are bypassed).
- **Current NF:** **1NF/2NF** (legacy repeating-group risk in `expertise` text + cross-relation derived `workload`).
- **Target NF:** **BCNF** (after dropping `analysts.expertise` and `analysts.workload`, leaving `analysts(user_id PK/FK)` as pure role-subtype entity and `v_analyst_workload` as authoritative workload view).

### 4. `expertise`
- **Attributes & Types:** `expertise_id` (INT), `expertise_name` (VARCHAR(120)), `description` (TEXT).
- **Primary Key / Candidate Keys:** `{expertise_id}`, `{expertise_name}`
- **Foreign Keys:** None
- **Prime / Non-Prime:** Prime: `expertise_id`, `expertise_name`; Non-Prime: `description`.
- **FDs:** `expertise_id → expertise_name, description`; `expertise_name → expertise_id, description`.
- **Current NF:** **BCNF** → **Target NF:** **BCNF**.

### 5. `analyst_expertise`
- **Attributes & Types:** `analyst_id` (INT), `expertise_id` (INT), `proficiency_level` (INT), `years_of_experience` (INT).
- **Primary Key / Candidate Keys:** `{analyst_id, expertise_id}` (composite CK).
- **Foreign Keys:** `analyst_id → analysts(user_id)`, `expertise_id → expertise(expertise_id)`.
- **Prime / Non-Prime:** Prime: `analyst_id`, `expertise_id`; Non-Prime: `proficiency_level`, `years_of_experience`.
- **FDs:** `(analyst_id, expertise_id) → proficiency_level, years_of_experience`.
- **Partial / Transitive / MVDs:** Neither `analyst_id` nor `expertise_id` alone determines `proficiency_level` or `years_of_experience`. No transitive dependencies.
- **Current NF:** **BCNF** (note: synthetic backfill defaults `4` and `3` will be made nullable `NULL` when unverified) → **Target NF:** **BCNF**.

### 6. `incidents`
- **Attributes & Types:** `incident_id` (INT), `title` (VARCHAR(200)), `description` (TEXT), `type_id` (INT), `severity_id` (INT), `reported_by` (INT), `status` (VARCHAR), `reported_date` (TIMESTAMPTZ), `first_response_at` (TIMESTAMPTZ), `resolved_date` (TIMESTAMPTZ), `archived_at` (TIMESTAMPTZ), `archived_by` (INT), `sla_policy_id` (INT).
- **Primary Key / Candidate Keys:** `{incident_id}`
- **Foreign Keys:** `type_id → incident_types`, `severity_id → severity`, `reported_by → users`, `archived_by → users`, `sla_policy_id → sla_policies`.
- **FDs:** `incident_id → title, description, type_id, severity_id, reported_by, status, reported_date, first_response_at, resolved_date, archived_at, archived_by, sla_policy_id`. Note: `sla_policy_id → severity_id` holds when policy matches current severity; retained together with explicit semantics (`severity_id` = current severity, `sla_policy_id` = historical SLA version locked at creation/escalation, enforced by trigger).
- **Current NF:** **3NF** (with `sla_policy_id → severity_id` consistency constraint) → **Target NF:** **3NF** (justified historical policy reference). **Correction (2026-12-27):** this is **2NF**, not 3NF, because `incident_id → sla_policy_id → severity_id` is transitive. The design is unchanged.

### 7. `incident_types`
- **Attributes & Types:** `type_id` (INT), `name` (VARCHAR(100)), `description` (TEXT).
- **Candidate Keys:** `{type_id}`, `{name}`.
- **FDs:** `type_id ↔ name`, `{type_id} → description`.
- **Current NF:** **BCNF** → **Target NF:** **BCNF**.

### 8. `severity`
- **Attributes & Types:** `severity_id` (INT), `level` (VARCHAR(20)), `response_sla_hours` (INT **LEGACY**), `resolution_sla_hours` (INT **LEGACY**).
- **Candidate Keys:** `{severity_id}`, `{level}`.
- **Redundancy & Anomalies:** `response_sla_hours` and `resolution_sla_hours` duplicate the active version in `sla_policies`. Updating an SLA policy creates an update anomaly if `severity` is not updated simultaneously.
- **Current NF:** **3NF locally, cross-table redundancy with `sla_policies`**.
- **Target NF:** **BCNF** (after dropping `response_sla_hours` and `resolution_sla_hours` from `severity`, keeping `severity(severity_id PK, level UNIQUE)`).

### 9. `sla_policies`
- **Attributes & Types:** `policy_id` (INT), `severity_id` (INT), `version` (INT), `response_hours` (INT), `resolution_hours` (INT), `effective_from` (TIMESTAMPTZ), `effective_until` (TIMESTAMPTZ), `created_by` (INT), `created_at` (TIMESTAMPTZ).
- **Primary Key:** `policy_id`
- **Candidate Keys:** `{policy_id}`, `{severity_id, version}`
- **Foreign Keys:** `severity_id → severity`, `created_by → users`.
- **FDs:** `policy_id → severity_id, version, response_hours, resolution_hours, effective_from, effective_until, created_by, created_at`; `(severity_id, version) → policy_id, ...`.
- **Current NF:** **BCNF** → **Target NF:** **BCNF** (plus partial unique index `uq_sla_policy_one_active_per_severity` ensuring at most one `effective_until IS NULL` per `severity_id`).

### 10. `incident_status_history`
- **Attributes & Types:** `history_id` (INT), `incident_id` (INT), `old_status` (VARCHAR), `new_status` (VARCHAR), `changed_by` (INT), `reason` (TEXT), `changed_at` (TIMESTAMPTZ).
- **Candidate Keys:** `{history_id}`
- **FDs:** `history_id → incident_id, old_status, new_status, changed_by, reason, changed_at`.
- **Current NF:** **BCNF** (temporal append-only audit trail) → **Target NF:** **BCNF**.

### 11. `assets`
- **Attributes & Types:** `asset_id` (INT), `name` (VARCHAR(150)), `type` (VARCHAR(100) **LEGACY**), `asset_type_id` (INT, FK), `ip_address` (VARCHAR(45) **LEGACY**), `department` (VARCHAR(120) **LEGACY**), `department_id` (INT, FK).
- **Primary Key / Candidate Keys:** `{asset_id}` (and `{ip_address}` legacy).
- **Foreign Keys:** `asset_type_id → asset_types`, `department_id → departments`.
- **Redundancy & Anomalies:**
  - `asset_type_id → type` (transitive/legacy redundancy)
  - `department_id → department` (transitive/legacy redundancy)
  - `ip_address` duplicates `asset_network_addresses` and blocks multi-NIC / historical IP modeling.
- **Current NF:** **2NF** (violates 3NF due to legacy `type` and `department` alongside FKs, plus redundant `ip_address`).
- **Target NF:** **BCNF** (after dropping `assets.type`, `assets.department`, and `assets.ip_address`).

### 12. `asset_types`
- **Attributes & Types:** `asset_type_id` (INT), `type_name` (VARCHAR(100)), `description` (TEXT).
- **Candidate Keys:** `{asset_type_id}`, `{type_name}`.
- **Current NF:** **BCNF** → **Target NF:** **BCNF**.

### 13. `asset_network_addresses`
- **Attributes & Types:** `address_id` (INT), `asset_id` (INT), `ip_address` (INET), `interface_name` (VARCHAR(64)), `is_primary` (BOOLEAN), `assigned_from` (TIMESTAMPTZ), `assigned_until` (TIMESTAMPTZ).
- **Candidate Keys:** `{address_id}` (plus temporal uniqueness on active primary IP per asset and active IP).
- **Foreign Keys:** `asset_id → assets(asset_id)`.
- **Current NF:** **BCNF** → **Target NF:** **BCNF** (with enforced partial unique indexes for active primary address and active IP).

### 14. `incident_assets`
- **Attributes & Types:** `incident_id` (INT), `asset_id` (INT), `impact_type` (VARCHAR(120)).
- **Candidate Keys:** `{incident_id, asset_id}`
- **FDs:** `(incident_id, asset_id) → impact_type`.
- **Current NF:** **BCNF** → **Target NF:** **BCNF**.

### 15. `incident_assignment`
- **Attributes & Types:** `assignment_id` (INT), `incident_id` (INT), `analyst_id` (INT), `assigned_date` (TIMESTAMPTZ), `role` (VARCHAR(100) **LEGACY**), `role_id` (INT, FK), `ended_at` (TIMESTAMPTZ), `ended_by` (INT).
- **Primary Key / Candidate Keys:** `{assignment_id}` (plus partial uniqueness `(incident_id, analyst_id) WHERE ended_at IS NULL`).
- **Foreign Keys:** `incident_id → incidents`, `analyst_id → analysts`, `role_id → assignment_roles`, `ended_by → users`.
- **Transitive Dependency:** `assignment_id → role_id → role`.
- **Anomalies:** `role` can diverge from `assignment_roles.role_name`.
- **Current NF:** **2NF** (violates 3NF due to `role_id → role`).
- **Target NF:** **BCNF** (after dropping `incident_assignment.role` and enforcing single active Primary Analyst via trigger).

### 16. `assignment_roles`
- **Attributes & Types:** `role_id` (INT), `role_name` (VARCHAR(100)), `description` (TEXT).
- **Candidate Keys:** `{role_id}`, `{role_name}`.
- **Current NF:** **BCNF** → **Target NF:** **BCNF**.

### 17. `actions`
- **Attributes & Types:** `action_id` (INT), `incident_id` (INT), `performed_by` (INT), `description` (TEXT), `action_date` (TIMESTAMPTZ).
- **Candidate Keys:** `{action_id}`.
- **Current NF:** **BCNF** → **Target NF:** **BCNF**.

### 18. `threat_actors`
- **Attributes & Types:** `actor_id` (INT), `alias` (VARCHAR(120)), `description` (TEXT).
- **Candidate Keys:** `{actor_id}`, `{alias}`.
- **Current NF:** **BCNF** → **Target NF:** **BCNF**.

### 19. `incident_threat_actors`
- **Attributes & Types:** `incident_id` (INT), `actor_id` (INT).
- **Candidate Keys:** `{incident_id, actor_id}` (all-key relation).
- **Current NF:** **BCNF / 4NF** → **Target NF:** **BCNF / 4NF**.

### 20. `audit_logs`
- **Attributes & Types:** `log_id` (INT), `incident_id` (INT), `performed_by` (INT), `action_type` (VARCHAR(100)), `action_data` (JSON), `hash` (VARCHAR(64)), `prev_hash` (VARCHAR(64)), `timestamp` (TIMESTAMPTZ).
- **Candidate Keys:** `{log_id}`, `{hash}`, `{prev_hash}`.
- **Classification:** Immutable append-only cryptographic hash chain (`trg_audit_logs_immutable`). Structured `action_data` JSON is a justified immutable snapshot domain.
- **Current NF:** **BCNF (with justified JSON payload exception)** → **Target NF:** **BCNF (Justified Snapshot Exception)**.

### 21. `audit_checkpoints`
- **Attributes & Types:** `checkpoint_id` (INT), `last_log_id` (INT), `records_count` (INT), `chain_head_hash` (VARCHAR(64)), `checkpoint_signature` (VARCHAR(64)), `created_by` (INT), `created_at` (TIMESTAMPTZ).
- **Candidate Keys:** `{checkpoint_id}`.
- **Classification:** Cryptographic verification snapshot (`records_count` and `chain_head_hash` are point-in-time HMAC-signed values).
- **Current / Target NF:** **3NF / Justified Cryptographic Snapshot Exception**. **Correction (2026-12-27):** this is **2NF**, not 3NF, because `last_log_id → records_count, chain_head_hash` holds and `last_log_id` is not a key. The design is unchanged.

### 22. `event_outbox`
- **Attributes & Types:** `event_id` (INT), `aggregate_type` (VARCHAR(80)), `aggregate_id` (INT), `event_type` (VARCHAR(100)), `payload` (JSON), `idempotency_key` (VARCHAR(128)), `status` (VARCHAR(24)), `retry_count` (INT), `next_retry_at` (TIMESTAMPTZ), `created_at` (TIMESTAMPTZ), `processed_at` (TIMESTAMPTZ), `last_error` (TEXT).
- **Candidate Keys:** `{event_id}`, `{idempotency_key}`.
- **Classification:** Transactional outbox for PostgreSQL → MongoDB eventual consistency. `payload` JSON is an immutable event message envelope.
- **Current / Target NF:** **BCNF (with justified JSON event-envelope exception)**.

---

## 3. Summary of Planned Schema Remediations (Phase 2 & Phase 5)

| Table | Legacy Redundancy Removed | Authoritative Normalized Mechanism |
|---|---|---|
| `users` | `department` | `department_id → departments(department_id)` |
| `assets` | `department`, `type`, `ip_address` | `department_id → departments`, `asset_type_id → asset_types`, `asset_network_addresses` |
| `analysts` | `expertise`, `workload` | `analyst_expertise → expertise` (nullable unverified proficiency/experience), `v_analyst_workload` |
| `incident_assignment` | `role`, legacy `role = 'Primary Analyst'` index | `role_id NOT NULL → assignment_roles`, trigger `trg_enforce_single_primary_analyst` |
| `severity` / `sla_policies` | `severity.response_sla_hours`, `severity.resolution_sla_hours` | `sla_policies` as sole SLA duration authority + `incidents.sla_policy_id NOT NULL` + consistency trigger |
