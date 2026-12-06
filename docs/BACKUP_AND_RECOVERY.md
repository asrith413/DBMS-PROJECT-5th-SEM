# CIMS 2.0 Backup & Recovery Guide

## Utility
Run [scripts/backup_databases.py](../scripts/backup_databases.py) to create a timestamped backup directory under `backups/<UTC_TIMESTAMP>/` containing:
- `cims_postgres.sql` (generated via `pg_dump -U cims -d cims --clean --if-exists`)
- `cims_logs_mongo.archive` (generated via `mongodump --db cims_logs --archive`)
- `manifest.json` (SHA-256 checksums, byte sizes, and capture duration)

## Latest Verified Backup
- **Timestamp**: `20261206T123900Z`
- **Duration**: `1413.05 ms`
- **Consistency Assumption**: Coordinated logical dump across PostgreSQL and MongoDB; any in-flight telemetry writes during outages are reconciled via PostgreSQL `event_outbox`.
- **Safety Rule**: Never restore over an operational database without explicit approval; always restore into an isolated test database first and verify `GET /audit/verify`.
