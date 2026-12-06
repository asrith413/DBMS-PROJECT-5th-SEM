-- CIMS 2.0 University DBMS Evaluation SQL Demonstration Script
-- Run with: docker exec -i cims-demo-postgres-1 psql -U cims -d cims < scripts/demo_queries.sql

-- 1. Schema & Object Inventory
\dt
\dv

-- 2. Derived Analyst Workload View (includes zero-assignment analysts)
SELECT * FROM v_analyst_workload;

-- 3. Temporal SLA Policy History & SLA Breach View
SELECT * FROM v_sla_policy_history;
SELECT incident_id, title, severity_level, sla_breached, fn_incident_sla_breached(incident_id) AS fn_breached
FROM v_sla_breach_report
ORDER BY incident_id LIMIT 10;

-- 4. Advanced SQL: Window Functions (RANK / DENSE_RANK / ROW_NUMBER)
SELECT
    i.incident_id,
    s.level AS severity,
    i.title,
    ROW_NUMBER() OVER (PARTITION BY s.level ORDER BY i.reported_date DESC) AS row_in_severity,
    DENSE_RANK() OVER (ORDER BY s.resolution_sla_hours ASC) AS urgency_rank
FROM incidents i
JOIN severity s ON s.severity_id = i.severity_id
LIMIT 15;

-- 5. Advanced SQL: GROUP BY ROLLUP
SELECT
    COALESCE(s.level, 'ALL_SEVERITIES') AS severity,
    COALESCE(i.status, 'ALL_STATUSES') AS status,
    COUNT(*) AS incident_count
FROM incidents i
JOIN severity s ON s.severity_id = i.severity_id
GROUP BY ROLLUP (s.level, i.status)
ORDER BY s.level NULLS LAST, i.status NULLS LAST;

-- 6. Recursive CTE: Incident Lifecycle Transitions
WITH RECURSIVE chain AS (
    SELECT history_id, incident_id, old_status, new_status, 1 AS step
    FROM incident_status_history
    WHERE old_status IS NULL
    UNION ALL
    SELECT h.history_id, h.incident_id, h.old_status, h.new_status, c.step + 1
    FROM incident_status_history h
    JOIN chain c ON h.incident_id = c.incident_id AND h.old_status = c.new_status AND h.history_id > c.history_id
    WHERE c.step < 6
)
SELECT incident_id, step, old_status, new_status
FROM chain
ORDER BY incident_id, step
LIMIT 20;

-- 7. Query Execution Plan with pg_trgm GIN index
EXPLAIN (ANALYZE, BUFFERS)
SELECT incident_id, title FROM incidents WHERE title ILIKE '%phishing%';
