# CIMS 2.0 — Attribute Closure & Candidate Key Minimality

## 1. Worked Example: `analyst_expertise`
Relation: `R(analyst_id, expertise_id, proficiency_level, years_of_experience)`  
FD Set `F`: `{(analyst_id, expertise_id) -> proficiency_level, years_of_experience}`

- `{analyst_id}+ = {analyst_id}` (no FD has `analyst_id` alone on LHS -> not a superkey)
- `{expertise_id}+ = {expertise_id}` (no FD has `expertise_id` alone on LHS -> not a superkey)
- `{analyst_id, expertise_id}+ = {analyst_id, expertise_id, proficiency_level, years_of_experience}` (contains all attributes -> superkey)
- **Minimality:** Neither proper subset `{analyst_id}` nor `{expertise_id}` is a superkey; therefore `{analyst_id, expertise_id}` is the unique minimal **Candidate Key**.
- **Prime attributes:** `analyst_id`, `expertise_id`
- **Non-prime attributes:** `proficiency_level`, `years_of_experience`

## 2. Worked Example: `sla_policies`
Relation: `R(policy_id, severity_id, version, response_hours, resolution_hours, effective_from, effective_until, created_by, created_at)`
- `{policy_id}+ = R` (Candidate Key 1)
- `{severity_id}+ = {severity_id}` (not a superkey)
- `{version}+ = {version}` (not a superkey)
- `{severity_id, version}+ = R` (Candidate Key 2, minimal because neither component alone determines `policy_id` or `response_hours`)
- **Prime attributes:** `policy_id`, `severity_id`, `version`

## 3. Worked Example: `users`
- `{user_id}+ = R` (Candidate Key 1)
- `{email}+ = R` (Candidate Key 2 — unique constraint on `email`)
- **Prime attributes:** `user_id`, `email`
- **Non-prime attributes:** `name`, `password_hash`, `role`, `department_id`, `created_at`
