# CIMS 2.0 — Minimal Cover Calculations

A minimal (canonical) cover `Fc` of an FD set `F` satisfies:
1. Every FD in `Fc` has a singleton right-hand side (`X -> A`).
2. No FD has extraneous attributes on the left-hand side.
3. No FD in `Fc` is redundant.

## Example 1: Pre-Normalization `users`
Original `F`:
1. `user_id -> name, email, department_id, department`
2. `email -> user_id`
3. `department_id -> department`

- **Step 1 (Singleton RHS):** `user_id -> name`, `user_id -> email`, `user_id -> department_id`, `user_id -> department`, `email -> user_id`, `department_id -> department`.
- **Step 2 (No extraneous LHS):** All LHS are singletons.
- **Step 3 (Remove redundant FDs):** `user_id -> department` is redundant because `user_id -> department_id` and `department_id -> department` imply it by transitivity!
- **Minimal Cover `Fc`:**
  - `user_id -> name`
  - `user_id -> email`
  - `user_id -> department_id`
  - `email -> user_id`
  - `department_id -> department` *(directly drives decomposition into `users(..., department_id)` and `departments(department_id, department_name)`!)*

## Example 2: `analyst_expertise`
Original `F`: `{(analyst_id, expertise_id) -> proficiency_level, years_of_experience}`
- **Singleton RHS:** `(analyst_id, expertise_id) -> proficiency_level`, `(analyst_id, expertise_id) -> years_of_experience`
- **Extraneous LHS check:** `{analyst_id}+ = {analyst_id}` (neither RHS is implied), `{expertise_id}+ = {expertise_id}` (neither RHS is implied). Neither attribute is extraneous.
- **Minimal Cover `Fc`:** Both singleton FDs remain.
