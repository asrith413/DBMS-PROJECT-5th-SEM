# CIMS 2.0 — Normalization Viva & Evaluation Guide (66 Q&A)

1. **Q: Why was normalization needed when CIMS already had primary keys?**
   **A:** Having a surrogate PK only avoids duplicate rows; it does not prevent transitive dependencies (e.g., `users.department_id -> users.department`) or repeating groups (`analysts.expertise`, `assets.ip_address`).
2. **Q: Which 9 legacy columns were removed in migration `20261206_0009`?**
   **A:** `users.department`, `assets.type`, `assets.department`, `assets.ip_address`, `analysts.expertise`, `analysts.workload`, `incident_assignment.role`, `severity.response_sla_hours`, and `severity.resolution_sla_hours`.
3. **Q: How is analyst workload computed after removing `analysts.workload`?**
   **A:** Dynamically via `v_analyst_workload`, counting `incident_assignment` rows where `ended_at IS NULL` and the linked incident is not `Resolved` or `Closed`.
4. **Q: Does a derived attribute like `analysts.workload` violate 3NF?**
   **A:** Technically it is a cross-relation redundancy rather than an intra-table transitive FD, but removing it eliminates synchronization anomalies if triggers are bypassed.
5. **Q: How do you enforce "one active Primary Analyst per incident" without `incident_assignment.role`?**
   **A:** PostgreSQL trigger `trg_enforce_single_primary_analyst` locks the parent `incidents` row `FOR UPDATE` and joins `assignment_roles` on `role_id`, avoiding invalid cross-table subqueries in partial indexes.
6. **Q: Why does `incidents` keep both `severity_id` and `sla_policy_id`?**
   **A:** `severity_id` is the current severity; `sla_policy_id` pins the historical SLA policy version active when created or escalated. `trg_validate_incident_sla_policy` enforces `sla_policies.severity_id = incidents.severity_id`.
7. **Q: Why are `proficiency_level` and `years_of_experience` nullable in `analyst_expertise`?**
   **A:** To avoid fabricating synthetic defaults when historical skill data is migrated without verified proficiency metrics.
8. **Q: How is `users.department` still shown in the UI after dropping the column?**
   **A:** Via relational joins (`User.department_rel -> Department.department_name`) exposed as a computed property on the ORM model and view `v_incident_overview`.
9. **Q: Why are `audit_logs.action_data` and `event_outbox.payload` kept as JSON?**
   **A:** They are immutable historical/event snapshots; decomposing them would break `SHA-256` hash-chain verification and atomic outbox delivery.
10. **Q: How are multiple IPv4/IPv6 addresses per asset modeled?**
    **A:** In `asset_network_addresses` using PostgreSQL `INET`, interface names, `is_primary`, and temporal `[assigned_from, assigned_until]` windows with partial unique indexes `uq_asset_primary_active_ip` and `uq_active_network_ip`.
11. **Q: What is 1NF and how does `analyst_expertise` satisfy it?**
    **A:** Every attribute is atomic with no repeating groups; comma-separated skill strings were decomposed into `(analyst_id, expertise_id)` rows.
12. **Q: Give a project-specific 2NF example.**
    **A:** In `incident_assets(incident_id, asset_id, impact_type)`, `impact_type` depends on the full composite key, while `title` stays in `incidents` and `name` stays in `assets`.
13. **Q: Give a project-specific 3NF example.**
    **A:** Dropping `assets.type` and `assets.department` eliminated `asset_id -> asset_type_id -> type` and `asset_id -> department_id -> department`.
14. **Q: What is the difference between 3NF and BCNF?**
    **A:** 3NF allows `X -> A` if `A` is prime; BCNF requires `X` to be a superkey for every nontrivial `X -> Y`.
15. **Q: Which tables in CIMS 2.0 are not in BCNF, and why?**
    **A:** 20 tables are in BCNF; `incidents` and `audit_checkpoints` are deliberately kept in 2NF. In `incidents`, `incident_id -> sla_policy_id -> severity_id` is transitive. In `audit_checkpoints`, `last_log_id -> records_count, chain_head_hash` holds, but `last_log_id` is not a key.
16. **Q: Why not force `incidents` into BCNF by dropping `severity_id`?**
    **A:** Dropping `severity_id` would force every severity filter/index/RLS/report query to join `sla_policies` just to read current severity; we accept the redundancy, and `trg_validate_incident_sla_policy` prevents the update anomaly it would normally cause.
17. **Q: What is 4NF and where does it apply in CIMS 2.0?**
    **A:** 4NF eliminates nontrivial multivalued dependencies (`X ->-> Y`). Independent M:N sets (`incident_assets`, `incident_threat_actors`, `incident_assignment`) live in separate relations.
18. **Q: What is a minimal cover and why compute it?**
    **A:** A canonical FD set with singleton RHS, no extraneous LHS attributes, and no redundant FDs. Removing `user_id -> department` from `{user_id -> department_id, department_id -> department}` directly guides 3NF decomposition.
19. **Q: How do you prove a decomposition is lossless?**
    **A:** For binary `R1, R2`, `(R1 ∩ R2)` must be a superkey of `R1` or `R2` (e.g. `department_id` in `departments`).
20. **Q: How do you verify lossless joins in practice?**
    **A:** Both formally (superkey intersection) and empirically via SQL join reconstruction count checks in `test_normalization_regression.py` and `/db-lab/normalization`.
21. **Q: What is an insertion anomaly in CIMS before normalization?**
    **A:** Unable to register a new department or expertise skill without first creating a user or analyst row.
22. **Q: What is an update anomaly in CIMS before normalization?**
    **A:** Updating a department name in `users.department` without updating `assets.department` caused conflicting department names.
23. **Q: What is a deletion anomaly in CIMS before normalization?**
    **A:** Deleting the last asset in a department erased that department's existence.
24. **Q: Why use expand-and-contract migration in `20261206_0009`?**
    **A:** Backfills missing FKs, updates all dependent views/triggers/functions first, and only then drops legacy columns so zero operational data is lost.
25. **Q: Why is MongoDB retained alongside normalized PostgreSQL?**
    **A:** Heterogeneous high-volume telemetry logs fit MongoDB's `$jsonSchema` document model, while relational ACID integrity lives in PostgreSQL 16.
26. **Q: What are the candidate keys of `users`?** — `{user_id}` and `{email}`.
27. **Q: What are the candidate keys of `sla_policies`?** — `{policy_id}` and `{severity_id, version}`.
28. **Q: What are the prime attributes of `analyst_expertise`?** — `analyst_id` and `expertise_id`.
29. **Q: What is `{analyst_id}+` in `analyst_expertise`?** — `{analyst_id}` (not a superkey).
30. **Q: What is `{analyst_id, expertise_id}+`?** — All 4 attributes of `analyst_expertise`.
31. **Q: Why does `analysts` only have `user_id` left?** — It is a 1:0..1 subtype of `users` representing analyst-role eligibility; skills live in `analyst_expertise` and workload is derived.
32. **Q: How does `sp_assign_incident` work without `incident_assignment.role`?** — It resolves `p_role` to `assignment_roles.role_id` and inserts `role_id`.
33. **Q: How does `v_asset_risk_profile` get IP and type now?** — Joins `asset_types`, `departments`, and active primary `asset_network_addresses`.
34. **Q: How does `v_sla_breach_report` get SLA hours now?** — Joins `sla_policies` via `incidents.sla_policy_id`.
35. **Q: What partial unique index protects `sla_policies`?** — `uq_sla_policy_one_active_per_severity` on `(severity_id) WHERE effective_until IS NULL`.
36. **Q: What partial unique indexes protect `asset_network_addresses`?** — `uq_asset_primary_active_ip` and `uq_active_network_ip` (`WHERE assigned_until IS NULL`).
37. **Q: What CHECK constraint protects temporal IP windows?** — `assigned_until IS NULL OR assigned_until >= assigned_from`.
38. **Q: What CHECK constraint protects SLA durations?** — `resolution_hours >= response_hours` and both `> 0`.
39. **Q: How are Armstrong's axioms used in CIMS?** — Transitivity (`user_id -> department_id -> department`) identified redundant attributes removed in 3NF.
40. **Q: Does surrogate PK `assignment_id` automatically make `incident_assignment` BCNF?** — No; before dropping `role`, `role_id -> role` violated 3NF/BCNF despite having surrogate PK `assignment_id`.
41. **Q: How is `audit_checkpoints` HMAC integrity preserved?** — Untouched anchor fields (`records_count`, `chain_head_hash`, `checkpoint_signature`).
42. **Q: Why not normalize `audit_logs.incident_id` out?** — `incident_id` is an indexed FK needed to query per-incident audit trails without scanning JSON.
43. **Q: How does `trg_validate_incident_transition` interact with normalization?** — Enforces valid state machine transitions (`Open -> Assigned -> Under Investigation -> In Progress -> Resolved -> Closed`) on `incidents.status`.
44. **Q: What is `ON DELETE RESTRICT` vs `CASCADE` in CIMS?** — Master/audit tables (`departments`, `severity`, `incident_types`, `audit_logs`) use `RESTRICT` to prevent deletion anomalies; child history/junctions (`incident_status_history`, `analyst_expertise`) use `CASCADE`.
45. **Q: How does `DatabaseLabPage` demonstrate normalization live?** — Fetches `/db-lab/normalization` and `/db-lab/schema`, displaying all 22 tables' FDs, closures, anomalies, and live SQL lossless join counts.
46. **Q: What happens if someone tries to insert a duplicate skill for an analyst?** — Rejected by composite PK `(analyst_id, expertise_id)` in PostgreSQL and `409 Conflict` in `/analysts/{id}/expertise`.
47. **Q: What happens if someone tries to assign an already-active IP to another asset?** — Rejected by `uq_active_network_ip` partial unique index.
48. **Q: What happens if `incidents.sla_policy_id` doesn't match `incidents.severity_id`?** — Rejected by `trg_validate_incident_sla_policy`.
49. **Q: How were existing populated rows migrated without downtime/loss?** — Scenario B tested a full `pg_dump` clone upgraded from `20261206_0008` to `20261206_0009` with 100% row preservation.
50. **Q: What is the single most important takeaway of CIMS 2.0 normalization?** — Eliminating all 9 redundant columns across 22 tables while preserving 100% of historical audit, SLA, and API compatibility.

## Isolation Levels

The Concurrency Lab (`/db-lab`, tab H) runs these cases live.

51. **Q: What is write skew?** — Two transactions read the same data, then update *different* rows, and together break a rule that each one checked. In the Lab, two sessions both see two analysts on call, so each signs one off, and nobody is left.
52. **Q: Why doesn't row locking on the updated rows prevent it?** — Each session updates a different row, so neither waits for the other. You would have to lock the rows you *read*, for example with `SELECT ... FOR UPDATE` on every on-call row.
53. **Q: Does `REPEATABLE READ` prevent write skew in PostgreSQL?** — No. It is snapshot isolation: it prevents dirty, non-repeatable and phantom reads, but not write skew. Only `SERIALIZABLE` does.
54. **Q: How does `SERIALIZABLE` stop it?** — PostgreSQL uses Serializable Snapshot Isolation. It tracks read/write dependencies between transactions and aborts one with SQLSTATE `40001` when they could form a cycle. It does this without blocking, so the application must retry.
55. **Q: Which level does CIMS use, and why?** — `READ COMMITTED`, the PostgreSQL default, with `SELECT ... FOR UPDATE` on the incident being changed and an advisory lock for the audit chain. The conflicts are on a known row, so explicit locks are enough and no retry logic is needed.
56. **Q: Why does the demonstration use its own table?** — The anomaly only appears when transactions commit, so it cannot be rolled back. `lab.on_call` keeps it away from operational data.

## Keeping PostgreSQL And MongoDB Consistent

To show this live: run `docker compose stop mongodb`, add a security log, then run `docker compose start mongodb`. The log appears by itself.

57. **Q: How do you keep the two databases consistent without a distributed transaction?** — With a transactional outbox. A security log is first committed to `event_outbox` in PostgreSQL, then delivered to MongoDB. The result is eventual consistency.
58. **Q: Why not write to MongoDB first?** — If PostgreSQL then failed to commit, MongoDB would hold a log that PostgreSQL knows nothing about. Committing to one database first gives a single source of truth to recover from.
59. **Q: A crash after delivery but before the event is marked `PROCESSED` causes a second delivery. Is that a problem?** — No. Delivery is at-least-once, and it is an upsert on the unique `log_id`, so the second one changes nothing.
60. **Q: What if the user submits the same log twice because the response was lost?** — The page sends an `Idempotency-Key`. `event_outbox.idempotency_key` is `UNIQUE`, so the second request returns the first log instead of creating another.

## Severity Suggestion Model

61. **Q: Where does the project use machine learning?** — To suggest a severity on the incident form. TF-IDF turns the text into word scores and logistic regression picks a level. Similar incidents reuses TF-IDF, but only to compare text. The analyst ranking is a fixed weighted formula, not machine learning.
62. **Q: How accurate is it?** — 71% on held-out examples, where guessing scores 25%, and 96% within one level. The 332 training incidents are made up, so accuracy on real incidents would probably be lower. That is why it only advises.
63. **Q: Why not report accuracy on the training data?** — A model can memorise its training data. The earlier version scored 100% on its own 32 examples but about 25% on unseen ones, which is no better than guessing.

## Similar Incidents

64. **Q: How are similar incidents found?** — TF-IDF turns each incident's text into a vector, and cosine similarity measures the angle between two vectors. Incidents above a cutoff of 0.25 are listed, with the words they share.
65. **Q: Could it reveal an incident the user may not open?** — No. The query only selects incidents that the user may open, and row-level security in PostgreSQL applies the same rule again. The comparison never sees any others.
66. **Q: How would this scale to a million incidents?** — Comparing everything on each request would be too slow. I would store one vector per incident with the `pgvector` extension and use an index such as HNSW to find the nearest ones in SQL.
