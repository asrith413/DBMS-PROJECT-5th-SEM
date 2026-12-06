# CIMS 2.0 GitHub Actions CI Failure Analysis

**Failed Run:** https://github.com/asrith413/DBMS-PROJECT-5th-SEM/actions/runs/47651857429  
**Failed Job:** `backend-tests` (`Run unit and PostgreSQL integration tests`)  
**Commit:** `926297e92b76b10c8a66870512e8281a03dead87`  
**Branch:** `feature/cims-v2-dbms-enhancements`  

---

## 1. Exact Failing Command & Error Output

Command executed in `.github/workflows/ci.yml`:
```bash
alembic upgrade head
pytest -v
```

- All 8 Alembic migrations (`20261122_0001` through `20261206_0008`) succeeded on the fresh PostgreSQL 16 container.
- `81` of `82` pytest tests passed.
- **1 test failed**:
  `FAILED tests/test_postgres_integration.py::test_postgresql_triggers_views_rls_and_procedures`
  ```text
  > with pytest.raises(DBAPIError):
  E Failed: DID NOT RAISE <class 'sqlalchemy.exc.DBAPIError'>
  tests/test_postgres_integration.py:25: Failed
  ```

---

## 2. Root Cause Analysis

1. **Empty CI Database vs. Populated Local Database**:
   - Locally, the `cims` PostgreSQL database already contained seeded `users`, `incidents`, and `audit_logs` rows.
   - In GitHub Actions CI, `alembic upgrade head` initializes a **fresh, empty** PostgreSQL 16 database with `0` rows in `audit_logs` and `0` rows in `incidents`.
2. **Row-Level Trigger Behavior on Zero Matched Rows**:
   - `trg_audit_logs_immutable` is defined as `BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW`.
   - In PostgreSQL, a `FOR EACH ROW` trigger does **not** execute when a `DELETE` statement matches zero rows.
   - Because `audit_logs` was empty in CI, `DELETE FROM audit_logs WHERE log_id = (SELECT MIN(log_id) FROM audit_logs)` matched `0` rows and succeeded silently without invoking `fn_prevent_audit_log_mutation()`.
3. **Vacuous RLS Check on Empty `incidents` Table**:
   - Section 3 of `test_postgresql_triggers_views_rls_and_procedures` queried `SELECT COUNT(*) FROM incidents` under `SET LOCAL ROLE cims_app` with `REPORTER` context, which would also pass vacuously on an empty `incidents` table rather than proving cross-user isolation with populated rows.

---

## 3. Required Fixes

1. Seed deterministic, isolated test fixtures directly inside `test_postgres_integration.py` (rolled back or cleaned up safely) containing:
   - Administrator, Analyst, and 2 Reporters (`reporter_a`, `reporter_b`).
   - Incident type, severity, active SLA policy, incidents owned by `reporter_a` and `reporter_b`, analyst assignment, and a valid hash-chained `audit_logs` row.
2. Verify `trg_audit_logs_immutable` blocks both `UPDATE` and `DELETE` on an existing `audit_logs` row (and `BEFORE TRUNCATE` statement-level trigger if added).
3. Verify `p_incidents_rbac` RLS policy meaningfully: `reporter_a` sees `1` incident (their own) and `0` of `reporter_b`'s incidents; `ANALYST` sees only assigned incidents; `ADMIN` sees all.
4. Exercise real PostgreSQL lifecycle triggers, stored functions (`sp_assign_incident`, `sp_resolve_incident`), and real MongoDB `$jsonSchema` / `$text` / outbox recovery against isolated test databases.
5. Separate migration validation, unit tests, PostgreSQL integration tests, and MongoDB integration tests in `.github/workflows/ci.yml` with readiness checks and JUnit XML reporting.
