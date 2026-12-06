# CIMS 2.0 — Normalization Test & Verification Report

## 1. Migration Validation
- **Scenario A (Fresh Empty Database `cims_norm_fresh_test`):** `alembic upgrade head` (`20261122_0001` → `20261206_0009`) exited 0 (`20261206_0009 (head)`).
- **Scenario B (Populated `0008` Clone `cims_norm_upgrade_test`):** `pg_dump` of operational `cims` DB upgraded cleanly to `20261206_0009 (head)` with 100% row preservation.

## 2. Automated Backend & Integration Tests
- Command: `pytest -v --tb=short` with `TEST_POSTGRES_URL` pointed at `cims_norm_fresh_test` and `TEST_MONGODB_URI=mongodb://127.0.0.1:27017`
- **Result:** **85 passed, 0 failed, 0 skipped** (`66.04s`)
- Includes `tests/test_normalization_regression.py`:
  - Verifies `/departments`, `/asset-types`, `/expertise`, `/analysts/{id}/expertise` (multi-skill + duplicate rejection + `NULL` unverified proficiency/experience), `/assets/{id}/network-addresses` (multi-NIC + retire history), `/db-lab/normalization`, and `/db-lab/schema` (`relationships` present).
  - Verifies against live PostgreSQL `information_schema.columns` that all 9 legacy columns are removed and reconstructed joins match base table row counts (`incidents` and `assets`).

## 3. Frontend Production Build
- Command: `npm run build` in `frontend-web/`
- **Result:** **exited 0** (`vite v6.4.6`, `✓ 2110 modules transformed`, `16.37s`).

## 4. GitHub Actions CI Status
- Not yet pushed to `origin` (awaiting user push authorization on `feature/cims-v2-normalization`).
