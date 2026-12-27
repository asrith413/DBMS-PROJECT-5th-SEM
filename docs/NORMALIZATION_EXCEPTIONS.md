# CIMS 2.0 — Justified Normalization Exceptions

Not all database structures should be destructively decomposed when doing so compromises cryptographic integrity, historical accuracy, or asynchronous delivery guarantees.

## 1. `audit_logs` (Immutable Cryptographic Hash Chain)
- **Preserved Structure:** `action_data` (`JSON`) + `hash` (`SHA-256`) + `prev_hash` (`SHA-256`).
- **Why a Live Join Is Not Equivalent:** An audit entry records the exact state/payload at the moment an action occurred. Joining live mutable tables would reflect *current* names/statuses rather than historical facts, and altering `action_data` would break every historical `SHA-256` hash in the chain.
- **Immutability Enforcement:** `trg_audit_logs_immutable` blocks all `UPDATE` and `DELETE` statements on `audit_logs`.

## 2. `audit_checkpoints` (Point-in-Time HMAC Anchors)
- **Preserved Structure:** `records_count` and `chain_head_hash` stored alongside `checkpoint_signature`.
- **Justification:** `checkpoint_signature` is an HMAC-SHA256 over `(last_log_id, records_count, chain_head_hash)`. Even though `records_count` could be derived from `COUNT(*) WHERE log_id <= last_log_id`, storing the signed anchor values lets offline verifiers detect tampering or truncation immediately.
- **Normal Form:** 2NF. `last_log_id -> records_count, chain_head_hash` is a transitive dependency, because `last_log_id` is not a candidate key.

## 3. `event_outbox` (Transactional Outbox Event Envelope)
- **Preserved Structure:** `payload` (`JSON`) + `idempotency_key` + retry state.
- **Justification:** Implements the Transactional Outbox pattern for eventual consistency between PostgreSQL and MongoDB (`cims_logs`). Storing the serialized event envelope atomically in the same ACID transaction as the relational mutation guarantees at-least-once delivery without two-phase commit.

## 4. `incidents` (`severity_id` + `sla_policy_id`)
- **Preserved Structure:** Both `severity_id` (current severity) and `sla_policy_id` (pinned policy version).
- **Justification:** `sla_policies` can evolve over time (e.g., v1 -> v2). Pinning `sla_policy_id` preserves historical SLA deadlines for existing incidents while `trg_validate_incident_sla_policy` enforces `sla_policies.severity_id = incidents.severity_id` on every write. `severity_id` could be derived through `sla_policy_id`, but keeping it avoids a join in every severity filter and report.
- **Normal Form:** 2NF. `incident_id -> sla_policy_id -> severity_id` is a transitive dependency, so the table is denormalized on purpose.

## 5. MongoDB `cims_logs.security_logs`
- **Justification:** Heterogeneous telemetry logs (firewall packets, EDR alerts, auth anomalies) vary widely in nested metadata. Keeping them in MongoDB with `$jsonSchema` validation and `$text` search avoids sparse EAV tables in PostgreSQL.
