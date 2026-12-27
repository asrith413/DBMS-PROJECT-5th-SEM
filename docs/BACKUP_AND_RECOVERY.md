# CIMS 2.0 Backup & Recovery Guide

## Utility
Run [scripts/backup_databases.py](../scripts/backup_databases.py) to create a timestamped backup directory under `backups/<UTC_TIMESTAMP>/` containing:
- `cims_postgres.sql` (generated via `pg_dump -U cims -d cims --clean --if-exists`)
- `cims_logs_mongo.archive` (generated via `mongodump --db cims_logs --archive`)
- `manifest.json` (SHA-256 checksums, byte sizes, and capture duration)

## Latest Verified Backup
- **Timestamp**: `20261227T150437Z`, taken before migration `20261227_0010`
- **Duration**: `1131.71 ms`
- **Restore test**: restored into empty PostgreSQL 16 and MongoDB 8.0 containers. PostgreSQL row counts, incident contents and the audit chain head matched the original, and MongoDB held the same number of logs.
- **Consistency Assumption**: Coordinated logical dump across PostgreSQL and MongoDB; any in-flight telemetry writes during outages are reconciled via PostgreSQL `event_outbox`.
- **Safety Rule**: Never restore over an operational database without explicit approval; always restore into an isolated test database first and verify `GET /audit/verify`.

## Restoring Into A New Server

`pg_dump` saves grants but not the roles they refer to. On a new PostgreSQL server, create the roles before loading the dump:

```sql
CREATE ROLE cims_app;
CREATE ROLE cims_readonly;
CREATE ROLE cims_auditor;
CREATE ROLE cims_reporting;
```

After loading it, run `scripts/init_db.py` to apply any newer migrations and create the API and SQL console logins.
