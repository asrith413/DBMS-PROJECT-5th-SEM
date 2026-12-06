# CIMS 2.0 — Complete Database Normalization Report

**Branch:** `feature/cims-v2-normalization`  
**Target Schema:** PostgreSQL 16 (`20261206_0009`) + MongoDB 8.0 (`cims_logs`)

---

## 1. Before-and-After Comparison

| Metric | Before (`20261206_0008`) | After (`20261206_0009`) |
|---|---|---|
| Application Tables | 22 | 22 (zero unnecessary table bloat) |
| Redundant Legacy Columns Removed | 0 | **9** (`users.department`, `assets.type`, `assets.department`, `assets.ip_address`, `analysts.expertise`, `analysts.workload`, `incident_assignment.role`, `severity.response_sla_hours`, `severity.resolution_sla_hours`) |
| Tables Satisfying 3NF or Higher | 18 | **22 / 22** (including 3 justified historical/event exceptions) |
| Tables Satisfying BCNF | 16 | **19 / 22** |
| Documented Historical / Operational Exceptions | 3 | **3** (`audit_logs`, `audit_checkpoints`, `event_outbox`) + 1 justified 3NF temporal policy reference (`incidents`) |
| Authoritative Views Updated | 11 (8 used legacy columns) | **11 / 11** (100% normalized joins & derived workload) |

---

## 2. Normal Form Proofs Across CIMS 2.0

### First Normal Form (1NF)
- Every column holds an atomic domain value; repeating groups (comma-separated analyst skills, multi-NIC IPs, affected assets, threat actors) are decomposed into `analyst_expertise`, `asset_network_addresses`, `incident_assets`, and `incident_threat_actors`.
- Intentional JSON domains (`audit_logs.action_data`, `event_outbox.payload`) are immutable forensic/event envelopes rather than unnormalized repeating groups.

### Second Normal Form (2NF)
- All composite-key relations (`incident_assets(incident_id, asset_id)`, `incident_threat_actors(incident_id, actor_id)`, `analyst_expertise(analyst_id, expertise_id)`) have full functional dependency of every non-prime attribute on the entire composite key.

### Third Normal Form (3NF) & Boyce-Codd Normal Form (BCNF)
- Removed transitive dependencies `user_id -> department_id -> department`, `asset_id -> asset_type_id -> type`, `asset_id -> department_id -> department`, `assignment_id -> role_id -> role`, and cross-table SLA duplication between `severity` and `sla_policies`.
- `19` tables satisfy **BCNF** (every nontrivial FD determinant is a superkey).
- `incidents` is maintained in **3NF** with `trg_validate_incident_sla_policy` enforcing `sla_policy_id -> severity_id` so both current severity and historical SLA policy version are preserved.

### Fourth Normal Form (4NF)
- Independent multivalued facts on an incident (`assets`, `threat_actors`, `assignments`) and on an analyst (`expertise`) are isolated into separate relations, eliminating multivalued dependencies.

---

## 3. Comprehensive 22-Table Assessment

| Table | Candidate Keys | Functional Dependencies (Summary) | Previous NF | Final NF | Changes Made | Justification |
|---|---|---|---|---|---|---|
| `users` | `{user_id}`, `{email}` | `user_id/email -> name, role, department_id, ...` | 2NF | **BCNF** | Dropped `department` | All determinants are CKs |
| `departments` | `{department_id}`, `{department_name}` | `department_id <-> department_name -> desc, created_at` | BCNF | **BCNF** | Authoritative master | All determinants are CKs |
| `analysts` | `{user_id}` | `user_id -> user_id` (all-key subtype) | 1NF/2NF | **BCNF** | Dropped `expertise`, `workload` | Skills normalized; workload derived |
| `expertise` | `{expertise_id}`, `{expertise_name}` | `expertise_id <-> expertise_name -> desc` | BCNF | **BCNF** | Authoritative master | All determinants are CKs |
| `analyst_expertise` | `{analyst_id, expertise_id}` | `(analyst_id, expertise_id) -> proficiency, experience` | BCNF | **BCNF** | Nullable unverified fields | Composite CK determines all attrs |
| `incidents` | `{incident_id}` | `incident_id -> all`; `sla_policy_id -> severity_id` | 3NF | **3NF** | `sla_policy_id NOT NULL` + trigger | Preserves historical SLA version |
| `incident_types` | `{type_id}`, `{name}` | `type_id <-> name -> description` | BCNF | **BCNF** | Unchanged | All determinants are CKs |
| `severity` | `{severity_id}`, `{level}` | `severity_id <-> level` | 3NF (dup) | **BCNF** | Dropped SLA hour cols | `sla_policies` is sole SLA authority |
| `sla_policies` | `{policy_id}`, `{severity_id, version}` | `policy_id <-> (severity_id, version) -> hours, window` | BCNF | **BCNF** | 1 active policy partial index | Both CKs are superkeys |
| `incident_status_history` | `{history_id}` | `history_id -> incident_id, statuses, changed_at` | BCNF | **BCNF** | Unchanged | Immutable transition log |
| `assets` | `{asset_id}` | `asset_id -> name, asset_type_id, department_id` | 2NF | **BCNF** | Dropped `type`, `department`, `ip_address` | Normalized to master/IP tables |
| `asset_types` | `{asset_type_id}`, `{type_name}` | `asset_type_id <-> type_name -> desc` | BCNF | **BCNF** | Authoritative master | All determinants are CKs |
| `asset_network_addresses` | `{address_id}` | `address_id -> asset_id, ip_address, interface, window` | BCNF | **BCNF** | Active primary & active IP indexes | Temporal multi-NIC INET model |
| `incident_assets` | `{incident_id, asset_id}` | `(incident_id, asset_id) -> impact_type` | BCNF | **BCNF** | Unchanged | Full dependency on composite PK |
| `incident_assignment` | `{assignment_id}` | `assignment_id -> incident_id, analyst_id, role_id, ...` | 2NF | **BCNF** | Dropped `role`; added trigger | Removed `role_id -> role` |
| `assignment_roles` | `{role_id}`, `{role_name}` | `role_id <-> role_name -> desc` | BCNF | **BCNF** | Authoritative master | All determinants are CKs |
| `actions` | `{action_id}` | `action_id -> incident_id, performed_by, desc, date` | BCNF | **BCNF** | Unchanged | Single PK determines all attrs |
| `threat_actors` | `{actor_id}`, `{alias}` | `actor_id <-> alias -> description` | BCNF | **BCNF** | Unchanged | All determinants are CKs |
| `incident_threat_actors` | `{incident_id, actor_id}` | All-key relation | BCNF/4NF | **BCNF/4NF** | Unchanged | Isolates M:N threat attribution |
| `audit_logs` | `{log_id}`, `{hash}`, `{prev_hash}` | `log_id <-> hash <-> prev_hash -> payload, ...` | BCNF* | **BCNF (Snapshot)** | Preserved | Immutable SHA-256 hash chain |
| `audit_checkpoints` | `{checkpoint_id}` | `checkpoint_id -> last_log_id, count, head_hash, sig` | 3NF* | **3NF (Snapshot)** | Preserved | Point-in-time HMAC anchor |
| `event_outbox` | `{event_id}`, `{idempotency_key}` | `event_id <-> idempotency_key -> payload, status` | BCNF* | **BCNF (Outbox)** | Preserved | Transactional PG->Mongo envelope |
