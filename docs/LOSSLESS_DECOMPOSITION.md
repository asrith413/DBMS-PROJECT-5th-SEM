# CIMS 2.0 — Lossless Decomposition Analysis

A binary decomposition of `R` into `R1` and `R2` is **lossless** if `(R1 ∩ R2) -> R1` or `(R1 ∩ R2) -> R2` holds in `F+`.

## 1. `users` and `departments`
- **Original:** `R(user_id, name, email, password_hash, role, department_id, department_name)`
- **Decomposed:** `R1 = users(user_id, name, email, password_hash, role, department_id)`, `R2 = departments(department_id, department_name, description, created_at)`
- **Shared Attribute:** `R1 ∩ R2 = {department_id}`
- **Proof:** `department_id -> department_name, description, created_at`, so `(R1 ∩ R2) -> R2`. Thus `R1 ⋈ R2` is formally lossless (with `LEFT JOIN` used when `users.department_id IS NULL`).

## 2. `assets`, `asset_types`, `departments`, and `asset_network_addresses`
- Each step joins on a superkey of the referenced table (`asset_type_id` in `asset_types`, `department_id` in `departments`, `asset_id` in `assets`), guaranteeing zero spurious tuples.

## 3. `incident_assignment` and `assignment_roles`
- `R1 ∩ R2 = {role_id}` and `role_id -> role_name, description` (`role_id` is superkey of `assignment_roles`). Formally lossless.

## 4. Data-Driven SQL Validation
Live lossless reconstruction checks are executed in `test_postgresql_legacy_columns_removed_and_lossless_joins_hold` and `GET /db-lab/normalization` (`incidents_lossless = True`, `assets_lossless = True`). Note: data validation confirms consistency on current instances, whereas the superkey intersection criterion provides the formal proof over all valid database instances.
