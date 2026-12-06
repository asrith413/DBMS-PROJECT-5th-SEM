# CIMS 2.0 Measured Benchmark Results

Measured directly against the live local PostgreSQL 16 and MongoDB 8.0 containers (`10` iterations + `1` warm-up per query).

| Operation | Iterations | Avg (ms) | Median (ms) | P95 (ms) | Min (ms) | Max (ms) |
|---|---:|---:|---:|---:|---:|---:|
| Incident search (pg_trgm ILIKE) | 10 | 2.56 | 1.692 | 10.206 | 1.5 | 10.206 |
| 3-table JOIN (incidents + types + severity) | 10 | 2.244 | 2.079 | 3.843 | 1.878 | 3.843 |
| SLA breach view (v_sla_breach_report) | 10 | 2.025 | 1.975 | 2.892 | 1.486 | 2.892 |
| Analyst workload view (v_analyst_workload) | 10 | 2.077 | 1.871 | 3.466 | 1.599 | 3.466 |
| Audit chain scan (audit_logs) | 10 | 2.655 | 2.359 | 5.78 | 1.776 | 5.78 |
| MongoDB $text search (security_logs) | 10 | 2.955 | 2.092 | 10.387 | 1.911 | 10.387 |
