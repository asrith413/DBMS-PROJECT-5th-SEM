# CIMS 2.0 — Final Relational Schema (PostgreSQL 16, Migration `20261206_0009`)

1. `DEPARTMENTS(department_id PK, department_name UNIQUE NOT NULL, description NOT NULL, created_at NOT NULL)`
2. `USERS(user_id PK, name NOT NULL, email UNIQUE NOT NULL, password_hash NOT NULL, role NOT NULL, department_id FK->DEPARTMENTS NULL, created_at NOT NULL)`
3. `ANALYSTS(user_id PK/FK->USERS)`
4. `EXPERTISE(expertise_id PK, expertise_name UNIQUE NOT NULL, description NOT NULL)`
5. `ANALYST_EXPERTISE(analyst_id PK/FK->ANALYSTS, expertise_id PK/FK->EXPERTISE, proficiency_level NULL CHECK(1..5), years_of_experience NULL CHECK(>=0))`
6. `INCIDENT_TYPES(type_id PK, name UNIQUE NOT NULL, description NOT NULL)`
7. `SEVERITY(severity_id PK, level UNIQUE NOT NULL)`
8. `SLA_POLICIES(policy_id PK, severity_id FK->SEVERITY NOT NULL, version NOT NULL, response_hours NOT NULL, resolution_hours NOT NULL, effective_from NOT NULL, effective_until NULL, created_by FK->USERS NULL, created_at NOT NULL)` — `UNIQUE(severity_id, version)`, partial `UNIQUE(severity_id) WHERE effective_until IS NULL`
9. `INCIDENTS(incident_id PK, title NOT NULL, description NOT NULL, type_id FK->INCIDENT_TYPES NOT NULL, severity_id FK->SEVERITY NOT NULL, sla_policy_id FK->SLA_POLICIES NOT NULL, reported_by FK->USERS NOT NULL, status NOT NULL, reported_date NOT NULL, first_response_at NULL, resolved_date NULL, archived_at NULL, archived_by FK->USERS NULL)`
10. `INCIDENT_STATUS_HISTORY(history_id PK, incident_id FK->INCIDENTS NOT NULL, old_status NULL, new_status NOT NULL, changed_by FK->USERS NOT NULL, reason NULL, changed_at NOT NULL)`
11. `ASSET_TYPES(asset_type_id PK, type_name UNIQUE NOT NULL, description NOT NULL)`
12. `ASSETS(asset_id PK, name NOT NULL, asset_type_id FK->ASSET_TYPES NOT NULL, department_id FK->DEPARTMENTS NOT NULL)`
13. `ASSET_NETWORK_ADDRESSES(address_id PK, asset_id FK->ASSETS NOT NULL, ip_address INET NOT NULL, interface_name NOT NULL, is_primary NOT NULL, assigned_from NOT NULL, assigned_until NULL)`
14. `INCIDENT_ASSETS(incident_id PK/FK->INCIDENTS, asset_id PK/FK->ASSETS, impact_type NOT NULL)`
15. `ASSIGNMENT_ROLES(role_id PK, role_name UNIQUE NOT NULL, description NOT NULL)`
16. `INCIDENT_ASSIGNMENT(assignment_id PK, incident_id FK->INCIDENTS NOT NULL, analyst_id FK->ANALYSTS NOT NULL, assigned_date NOT NULL, role_id FK->ASSIGNMENT_ROLES NOT NULL, ended_at NULL, ended_by FK->USERS NULL)`
17. `ACTIONS(action_id PK, incident_id FK->INCIDENTS NOT NULL, performed_by FK->USERS NOT NULL, description NOT NULL, action_date NOT NULL)`
18. `THREAT_ACTORS(actor_id PK, alias UNIQUE NOT NULL, description NOT NULL)`
19. `INCIDENT_THREAT_ACTORS(incident_id PK/FK->INCIDENTS, actor_id PK/FK->THREAT_ACTORS)`
20. `AUDIT_LOGS(log_id PK, incident_id FK->INCIDENTS NOT NULL, performed_by FK->USERS NOT NULL, action_type NOT NULL, action_data JSON NOT NULL, hash UNIQUE NOT NULL, prev_hash UNIQUE NOT NULL, timestamp NOT NULL)`
21. `AUDIT_CHECKPOINTS(checkpoint_id PK, last_log_id FK->AUDIT_LOGS NOT NULL, records_count NOT NULL, chain_head_hash NOT NULL, checkpoint_signature NOT NULL, created_by FK->USERS NULL, created_at NOT NULL)`
22. `EVENT_OUTBOX(event_id PK, aggregate_type NOT NULL, aggregate_id NOT NULL, event_type NOT NULL, payload JSON NOT NULL, idempotency_key UNIQUE NOT NULL, status NOT NULL, retry_count NOT NULL, next_retry_at NOT NULL, created_at NOT NULL, processed_at NULL, last_error NULL)`
