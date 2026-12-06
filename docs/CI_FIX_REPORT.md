# CIMS 2.0 GitHub Actions CI Fix Report

**Branch:** `feature/cims-v2-dbms-enhancements`  
**Prior Failing Run:** `47651857429` (Commit `926297e92b76b10c8a66870512e8281a03dead87`, Job `146089492868`)  
**Root-Cause Analysis:** [`docs/CI_FAILURE_ANALYSIS.md`](CI_FAILURE_ANALYSIS.md)

---

## 1. Root Cause Summary

1. **Row-level trigger assertion on an empty CI table (`backend/tests/test_postgres_integration.py`):**
   - `alembic upgrade head` succeeded across all 8 revisions (`20261122_0001` through `20261206_0008`), leaving an empty schema with zero rows in `audit_logs`.
   - `test_postgresql_triggers_views_and_procedures` executed `DELETE FROM audit_logs` inside `pytest.raises(DBAPIError)` without first inserting an `audit_logs` row.
   - Because `trg_audit_logs_immutable` is a `BEFORE UPDATE OR DELETE ... FOR EACH ROW` trigger, PostgreSQL never invoked `fn_prevent_audit_mutation()` when 0 rows matched.
2. **Incomplete integration isolation and RLS coverage:**
   - The RLS check ran `SELECT COUNT(*) FROM incidents` against an empty table without switching to the non-owner role (`cims_app`) or asserting per-role visibility (`REPORTER`, `ANALYST`, `ADMIN`).
   - Live MongoDB `$jsonSchema` validation and `$text` search were not exercised in CI.

---

## 2. Changes Implemented

| File | Summary of Changes |
|---|---|
| `docs/CI_FAILURE_ANALYSIS.md` | Documented exact failed CI logs, stack trace, root cause, and environment delta between local and CI. |
| `backend/tests/test_postgres_integration.py` | Added transaction-scoped fixture seeding (`outer_tx.rollback()` cleanup), verified `trg_audit_logs_immutable` on both `DELETE` and `UPDATE`, verified `trg_validate_incident_transition` (`Open -> Resolved` rejected), verified `sp_assign_incident` + `sp_resolve_incident` + `v_analyst_workload`, verified RLS policies under `SET LOCAL ROLE cims_app` with `set_config(...)` for `REPORTER`, `ANALYST`, and `ADMIN`, and added `test_mongodb_live_schema_validation_and_text_index` against an isolated ephemeral MongoDB database. |
| `.github/workflows/ci.yml` | Added MongoDB readiness wait, explicit `alembic heads` / `alembic history` validation, `alembic upgrade head` / `alembic current`, separated unit tests (`--junitxml=reports/unit-junit.xml`) and live PostgreSQL + MongoDB integration tests (`--junitxml=reports/integration-junit.xml`), JUnit artifact upload (`if: always()`), and `frontend-build` (`npm ci && npm run build`). |

---

## 3. Local Verification Results

1. **Migration Validation (Isolated Databases):**
   - `alembic heads`: `20261206_0008 (head)`
   - **Scenario A (Fresh Empty Database `cims_ci_fresh_test`):** `alembic upgrade head` succeeded cleanly from empty DB to `20261206_0008 (head)`.
   - **Scenario B (Upgrade from `20261206_0004` with Seeded Records `cims_ci_upgrade_test`):** Seeded `users`, `analysts`, `incident_types`, `severity`, `incidents`, and `incident_assignment` at `20261206_0004`; `alembic upgrade head` succeeded cleanly to `20261206_0008 (head)`.
2. **Isolated PostgreSQL & MongoDB Integration Tests:**
   - `pytest tests/test_postgres_integration.py -vv --tb=long` against `cims_ci_fresh_test` + local MongoDB: **2 passed, 0 failed** (`0.49s`).
3. **Full Backend Test Suite:**
   - `pytest -v --tb=short` with `TEST_POSTGRES_URL` pointed at `cims_ci_fresh_test` and `TEST_MONGODB_URI=mongodb://127.0.0.1:27017`: **83 passed, 0 failed, 0 skipped** (`142.01s`).
4. **Frontend Production Build:**
   - `npm run build` in `frontend-web/`: **exited 0** (`vite v6.4.6`, `✓ 2110 modules transformed`, built in `15.82s`).
5. **Cleanup:**
   - Dropped temporary databases `cims_ci_fresh_test` and `cims_ci_upgrade_test` after verification.
