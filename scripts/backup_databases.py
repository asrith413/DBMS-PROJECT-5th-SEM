"""Timestamped backup & manifest utility for PostgreSQL 16 and MongoDB 8.0."""

from datetime import datetime, timezone
import hashlib
import json
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKUP_ROOT = ROOT / "backups"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run_backup() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target_dir = BACKUP_ROOT / stamp
    target_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    pg_dump_file = target_dir / "cims_postgres.sql"
    pg_proc = subprocess.run(
        ["docker", "exec", "cims-demo-postgres-1", "pg_dump", "-U", "cims", "-d", "cims", "--clean", "--if-exists"],
        capture_output=True,
        check=True,
    )
    pg_dump_file.write_bytes(pg_proc.stdout)

    mongo_archive_file = target_dir / "cims_logs_mongo.archive"
    mongo_proc = subprocess.run(
        ["docker", "exec", "cims-demo-mongodb-1", "mongodump", "--db", "cims_logs", "--archive"],
        capture_output=True,
        check=True,
    )
    mongo_archive_file.write_bytes(mongo_proc.stdout)

    duration_ms = round((time.perf_counter() - t0) * 1000, 2)
    manifest = {
        "timestamp_utc": stamp,
        "duration_ms": duration_ms,
        "postgresql": {
            "database": "cims",
            "file": pg_dump_file.name,
            "size_bytes": pg_dump_file.stat().st_size,
            "sha256": sha256_file(pg_dump_file),
        },
        "mongodb": {
            "database": "cims_logs",
            "file": mongo_archive_file.name,
            "size_bytes": mongo_archive_file.stat().st_size,
            "sha256": sha256_file(mongo_archive_file),
        },
        "consistency_note": "Coordinated logical snapshot; operational writes should be paused or reconciled via event_outbox.",
    }
    (target_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Backup complete: {target_dir} ({duration_ms} ms)")
    return target_dir


if __name__ == "__main__":
    run_backup()
