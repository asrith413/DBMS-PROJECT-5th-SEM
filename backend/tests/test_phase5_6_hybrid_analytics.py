from pymongo.errors import PyMongoError

from app.models import EventOutbox, Incident, IncidentStatus
from app.services.outbox_service import enqueue_outbox_event, process_pending_outbox_events


def test_outbox_recovers_after_temporary_mongodb_outage(context, admin_headers):
    db = context["db"]
    collection = context["collection"]
    incident_id = context["incident"].incident_id

    doc_payload = {
        "log_id": "outbox-recovery-test-001",
        "incident_id": incident_id,
        "source": "CrowdStrike EDR",
        "event_type": "malware_detection",
        "severity": "High",
        "description": "Outbox buffered telemetry during simulated Mongo outage.",
        "timestamp": "2026-12-06T12:00:00+00:00",
        "metadata": {"recovered": True},
    }
    event = enqueue_outbox_event(
        db,
        aggregate_type="security_log",
        aggregate_id=incident_id,
        event_type="SECURITY_LOG_CREATED",
        payload=doc_payload,
        idempotency_key="outbox-recovery-test-001",
    )
    db.commit()
    assert event.status == "PENDING"

    # Simulate first outage failure -> retry scheduled
    class FailingCollection:
        def update_one(self, *args, **kwargs):
            raise PyMongoError("Simulated MongoDB outage")

    first_attempt = process_pending_outbox_events(db, FailingCollection())
    assert first_attempt == {"processed": 0, "retried": 1, "failed": 0}
    db.refresh(event)
    assert event.retry_count == 1
    assert event.status == "PENDING"

    # Reset next_retry_at for immediate recovery test -> succeeds & idempotent
    event.next_retry_at = event.created_at
    db.commit()
    recovered = process_pending_outbox_events(db, collection)
    assert recovered == {"processed": 1, "retried": 0, "failed": 0}
    assert collection.count_documents({"log_id": "outbox-recovery-test-001"}) == 1

    # Idempotency: re-running does not duplicate document
    collection.update_one(
        {"log_id": "outbox-recovery-test-001"},
        {"$setOnInsert": doc_payload},
        upsert=True,
    )
    assert collection.count_documents({"log_id": "outbox-recovery-test-001"}) == 1
