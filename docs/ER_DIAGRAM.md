# CIMS 2.0 — Entity-Relationship Diagram (Normalized 22-Table Schema)

```mermaid
erDiagram
    DEPARTMENTS ||--o{ USERS : "employs"
    DEPARTMENTS ||--o{ ASSETS : "owns"
    USERS ||--o| ANALYSTS : "specializes_as"
    ANALYSTS ||--o{ ANALYST_EXPERTISE : "holds"
    EXPERTISE ||--o{ ANALYST_EXPERTISE : "categorizes"
    USERS ||--o{ INCIDENTS : "reports"
    INCIDENT_TYPES ||--o{ INCIDENTS : "classifies"
    SEVERITY ||--o{ INCIDENTS : "rates"
    SEVERITY ||--o{ SLA_POLICIES : "versions"
    SLA_POLICIES ||--o{ INCIDENTS : "governs"
    INCIDENTS ||--o{ INCIDENT_STATUS_HISTORY : "transitions"
    INCIDENTS ||--o{ INCIDENT_ASSIGNMENT : "assigned_via"
    ANALYSTS ||--o{ INCIDENT_ASSIGNMENT : "works_on"
    ASSIGNMENT_ROLES ||--o{ INCIDENT_ASSIGNMENT : "defines_role"
    ASSET_TYPES ||--o{ ASSETS : "classifies"
    ASSETS ||--o{ ASSET_NETWORK_ADDRESSES : "binds_ip"
    INCIDENTS ||--o{ INCIDENT_ASSETS : "impacts"
    ASSETS ||--o{ INCIDENT_ASSETS : "affected_in"
    INCIDENTS ||--o{ INCIDENT_THREAT_ACTORS : "attributed_to"
    THREAT_ACTORS ||--o{ INCIDENT_THREAT_ACTORS : "linked_in"
    INCIDENTS ||--o{ ACTIONS : "remediated_by"
    INCIDENTS ||--o{ AUDIT_LOGS : "audited_in"
    AUDIT_LOGS ||--o{ AUDIT_CHECKPOINTS : "anchored_by"
```
