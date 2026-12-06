# CIMS 2.0 Implementation Progress Tracker

**Branch:** `feature/cims-v2-dbms-enhancements`  
**Baseline Verified:** 75 backend pytest tests passing; Vite production build passing; Playwright E2E suite passing.

| Phase | Scope | Status | Notes |
|---|---|---|---|
| Baseline | Inspect repo, branch, baseline tests | DONE | 75 pytest passed, E2E passed |
| Phase 1 | Workload consistency, DB lifecycle trigger & constraints | IN_PROGRESS | Fixing `v_analyst_workload`, `fn_validate_incident_transition`, `incident_status_history`, relational constraints |
| Phase 2 | Normalization & temporal SLA policies | PENDING | `departments`, `expertise`, `analyst_expertise`, `asset_types`, `assignment_roles`, `sla_policies`, `first_response_at` |
| Phase 3 | Stored procedures, triggers & SQL views | PENDING | `sp_assign_incident`, `sp_reassign_incident`, `sp_unassign_incident`, `sp_resolve_incident`, `sp_escalate_incident`, `sp_archive_incident`, 8+ views |
| Phase 4 | PostgreSQL-level RBAC, RLS & audit integrity | PENDING | DB roles, GRANT/REVOKE, RLS policies, signed audit checkpoints |
| Phase 5 | Hybrid PostgreSQL + MongoDB transactional outbox | PENDING | `event_outbox`, worker/retry/backoff, Mongo JSON Schema validation |
| Phase 6 | Advanced SQL analytics, query optimization & benchmarks | PENDING | `pg_trgm`, `EXPLAIN (ANALYZE, BUFFERS)`, synthetic data generator, benchmarks |
| Phase 7 | Intelligent analyst assignment scoring | PENDING | Relational scoring formula (0.45/0.30/0.15/0.10) + UI |
| Phase 8 | Database Intelligence Lab | PENDING | Interactive ER, Normalization Lab, Profiler, Transaction/Concurrency/Integrity/Security/Hybrid/Backup labs |
| Phase 9 | Enterprise UI/UX & unified incident timeline | PENDING | Consistent enterprise console + unified timeline |
| Phase 10 | Real PostgreSQL & MongoDB integration tests + CI | PENDING | Dockerized PG+Mongo integration suite + GitHub Actions |
| Phase 11 | Backup & restore utilities | PENDING | `pg_dump`/`pg_restore`/`mongodump`/`mongorestore` + isolated restore verification |
| Phase 12 | Comprehensive academic DBMS documentation | PENDING | 20+ docs, syllabus mapping, 100+ viva Q&As |
| Phase 13 | Final validation & acceptance audit | PENDING | Full end-to-end verification & final report |
