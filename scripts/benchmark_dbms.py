"""Deterministic DBMS benchmark runner against live PostgreSQL + MongoDB."""

import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import text  # noqa: E402
from app.database.postgres import OwnerSessionLocal  # noqa: E402
from app.database.mongodb import get_security_logs_collection  # noqa: E402


def measure_sql(db, label: str, sql: str, iterations: int = 10) -> dict[str, object]:
    # Warm-up run
    db.execute(text(sql)).all()
    samples = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        db.execute(text(sql)).all()
        samples.append((time.perf_counter() - t0) * 1000.0)
    samples.sort()
    p95_idx = min(len(samples) - 1, int(0.95 * len(samples)))
    return {
        "name": label,
        "iterations": iterations,
        "avg_ms": round(statistics.mean(samples), 3),
        "median_ms": round(statistics.median(samples), 3),
        "p95_ms": round(samples[p95_idx], 3),
        "min_ms": round(samples[0], 3),
        "max_ms": round(samples[-1], 3),
    }


def main() -> None:
    db = OwnerSessionLocal()
    try:
        queries = [
            ("Incident search (pg_trgm ILIKE)", "SELECT incident_id, title FROM incidents WHERE title ILIKE '%phishing%' LIMIT 50"),
            ("3-table JOIN (incidents + types + severity)", "SELECT i.incident_id, i.title, it.name, s.level FROM incidents i JOIN incident_types it ON it.type_id = i.type_id JOIN severity s ON s.severity_id = i.severity_id ORDER BY i.reported_date DESC LIMIT 50"),
            ("SLA breach view (v_sla_breach_report)", "SELECT COUNT(*) FROM v_sla_breach_report WHERE sla_breached = TRUE"),
            ("Analyst workload view (v_analyst_workload)", "SELECT * FROM v_analyst_workload"),
            ("Audit chain scan (audit_logs)", "SELECT log_id, prev_hash, hash FROM audit_logs ORDER BY log_id ASC"),
        ]
        results = [measure_sql(db, label, sql) for label, sql in queries]

        # Measure MongoDB query
        col = get_security_logs_collection()
        col.find_one({})
        m_samples = []
        for _ in range(10):
            t0 = time.perf_counter()
            list(col.find({"$text": {"$search": "phishing"}}, {"_id": 0}).limit(50))
            m_samples.append((time.perf_counter() - t0) * 1000.0)
        m_samples.sort()
        results.append({
            "name": "MongoDB $text search (security_logs)",
            "iterations": 10,
            "avg_ms": round(statistics.mean(m_samples), 3),
            "median_ms": round(statistics.median(m_samples), 3),
            "p95_ms": round(m_samples[min(len(m_samples) - 1, 9)], 3),
            "min_ms": round(m_samples[0], 3),
            "max_ms": round(m_samples[-1], 3),
        })

        for r in results:
            print(f"{r['name']}: avg={r['avg_ms']}ms median={r['median_ms']}ms p95={r['p95_ms']}ms")

        out_md = ROOT / "docs" / "BENCHMARK_RESULTS.md"
        lines = [
            "# CIMS 2.0 Measured Benchmark Results",
            "",
            "Measured directly against the live local PostgreSQL 16 and MongoDB 8.0 containers (`10` iterations + `1` warm-up per query).",
            "",
            "| Operation | Iterations | Avg (ms) | Median (ms) | P95 (ms) | Min (ms) | Max (ms) |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for r in results:
            lines.append(
                f"| {r['name']} | {r['iterations']} | {r['avg_ms']} | {r['median_ms']} | {r['p95_ms']} | {r['min_ms']} | {r['max_ms']} |"
            )
        out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"Wrote {out_md}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
