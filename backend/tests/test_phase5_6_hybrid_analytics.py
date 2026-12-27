import threading
from uuid import uuid4

import pytest
from pymongo.errors import PyMongoError, ServerSelectionTimeoutError
from sqlalchemy import select

from app.database.mongodb import get_security_logs_collection
from app.main import app
from app.models import EventOutbox
from app.services import outbox_worker
from app.services.outbox_service import (
    MAX_OUTBOX_RETRIES,
    enqueue_outbox_event,
    process_pending_outbox_events,
)


class OfflineCollection:
    """Behaves like a collection whose server cannot be reached."""

    def _fail(self, *args, **kwargs):
        raise ServerSelectionTimeoutError("connection refused")

    update_one = find = _fail


@pytest.fixture()
def outage(context):
    app.dependency_overrides[get_security_logs_collection] = OfflineCollection


def log_payload(context, **changes):
    return {
        "incident_id": context["incident"].incident_id,
        "source": "Email Gateway",
        "event_type": "phishing_url",
        "severity": "High",
        "description": "Log written during an outage.",
        **changes,
    }


def outbox_events(context):
    context["db"].expire_all()
    return context["db"].scalars(select(EventOutbox)).all()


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


def test_log_is_stored_once_and_reported_as_stored(context, admin_headers):
    created = context["client"].post(
        "/security-logs", headers=admin_headers, json=log_payload(context)
    )
    assert created.status_code == 201, created.text
    assert created.json()["delivery_status"] == "stored"
    assert [event.status for event in outbox_events(context)] == ["PROCESSED"]
    assert context["collection"].count_documents({}) == 1


def test_retrying_during_an_outage_never_duplicates_a_log(context, admin_headers, outage):
    client = context["client"]
    headers = {**admin_headers, "Idempotency-Key": str(uuid4())}
    payload = log_payload(context)

    responses = [client.post("/security-logs", headers=headers, json=payload) for _ in range(3)]

    assert [response.status_code for response in responses] == [202, 202, 202]
    assert {response.json()["delivery_status"] for response in responses} == {"queued"}
    assert len({response.json()["log_id"] for response in responses}) == 1
    assert len(outbox_events(context)) == 1

    result = process_pending_outbox_events(context["db"], context["collection"])
    assert result == {"processed": 1, "retried": 0, "failed": 0}
    app.dependency_overrides[get_security_logs_collection] = lambda: context["collection"]
    late = client.post("/security-logs", headers=headers, json=payload)
    assert (late.status_code, late.json()["delivery_status"]) == (201, "stored")
    assert context["collection"].count_documents({}) == 1


def test_idempotency_key_cannot_hide_a_different_log(context, admin_headers):
    headers = {**admin_headers, "Idempotency-Key": str(uuid4())}
    post = context["client"].post
    assert post("/security-logs", headers=headers, json=log_payload(context)).status_code == 201
    changed = log_payload(context, description="Something else entirely.")
    assert post("/security-logs", headers=headers, json=changed).status_code == 409
    assert context["collection"].count_documents({}) == 1


def test_long_outage_never_marks_a_log_as_failed(context, admin_headers, outage):
    db = context["db"]
    for number in range(2):
        payload = log_payload(context, description=f"Waiting log {number}")
        context["client"].post("/security-logs", headers=admin_headers, json=payload)
    for _ in range(MAX_OUTBOX_RETRIES * 3):
        # Only the first event is tried: the second would hit the same timeout.
        result = process_pending_outbox_events(db, OfflineCollection())
        assert result == {"processed": 0, "retried": 1, "failed": 0}
    assert [(event.status, event.retry_count) for event in outbox_events(context)] == [
        ("PENDING", 0),
        ("PENDING", 0),
    ]
    assert process_pending_outbox_events(db, context["collection"])["processed"] == 2


def test_admin_can_retry_an_event_that_gave_up(context, admin_headers, outage):
    context["client"].post("/security-logs", headers=admin_headers, json=log_payload(context))
    event = outbox_events(context)[0]
    event.status, event.retry_count = "FAILED", MAX_OUTBOX_RETRIES
    context["db"].commit()
    app.dependency_overrides[get_security_logs_collection] = lambda: context["collection"]
    response = context["client"].post("/security-logs/outbox/process", headers=admin_headers)
    assert response.json() == {"processed": 1, "retried": 0, "failed": 0}


def test_reading_logs_during_an_outage_is_a_clear_503(context, admin_headers, outage):
    response = context["client"].get("/security-logs", headers=admin_headers)
    assert response.status_code == 503
    assert "unavailable" in response.json()["detail"]


def test_log_that_mongodb_cannot_store_is_refused_up_front(context, admin_headers):
    payload = log_payload(context, metadata={"count": 2**70})
    response = context["client"].post("/security-logs", headers=admin_headers, json=payload)
    assert response.status_code == 422
    assert outbox_events(context) == []


def test_worker_keeps_polling_after_an_error_and_stops(monkeypatch):
    calls = []
    recovered = threading.Event()

    def deliver():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("database restarting")
        recovered.set()

    monkeypatch.setattr(outbox_worker, "deliver_waiting_events", deliver)
    stop = outbox_worker.start_outbox_worker(0.01)
    assert recovered.wait(5)
    stop()
    assert not any(thread.name == "outbox-worker" for thread in threading.enumerate())
