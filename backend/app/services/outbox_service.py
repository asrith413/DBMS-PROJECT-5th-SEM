from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from pymongo.collection import Collection
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import EventOutbox


MAX_OUTBOX_RETRIES = 5


def enqueue_outbox_event(
    db: Session,
    *,
    aggregate_type: str,
    aggregate_id: int,
    event_type: str,
    payload: dict[str, Any],
    idempotency_key: str | None = None,
    status: str = "PENDING",
) -> EventOutbox:
    now = datetime.now(timezone.utc)
    event = EventOutbox(
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        event_type=event_type,
        payload=payload,
        idempotency_key=idempotency_key or str(uuid4()),
        status=status,
        retry_count=0,
        next_retry_at=now,
        processed_at=(now if status == "PROCESSED" else None),
    )
    db.add(event)
    db.flush()
    return event


def _upsert_mongo_log(collection: Collection[dict[str, Any]], payload: dict[str, Any]) -> None:
    document = dict(payload)
    if isinstance(document.get("timestamp"), str):
        document["timestamp"] = datetime.fromisoformat(document["timestamp"])
    log_id = document["log_id"]
    collection.update_one({"log_id": log_id}, {"$setOnInsert": document}, upsert=True)


def process_pending_outbox_events(
    db: Session,
    collection: Collection[dict[str, Any]],
    *,
    batch_size: int = 50,
) -> dict[str, int]:
    now = datetime.now(timezone.utc)
    events = db.scalars(
        select(EventOutbox)
        .where(EventOutbox.status == "PENDING", EventOutbox.next_retry_at <= now)
        .order_by(EventOutbox.event_id.asc())
        .limit(batch_size)
    ).all()

    processed = 0
    retried = 0
    failed = 0
    for event in events:
        try:
            if event.event_type == "SECURITY_LOG_CREATED":
                _upsert_mongo_log(collection, event.payload)
            event.status = "PROCESSED"
            event.processed_at = datetime.now(timezone.utc)
            event.last_error = None
            processed += 1
        except Exception as error:
            event.retry_count += 1
            event.last_error = f"{type(error).__name__}: {error}"
            if event.retry_count >= MAX_OUTBOX_RETRIES:
                event.status = "FAILED"
                failed += 1
            else:
                backoff_seconds = min(300, 15 * (2 ** (event.retry_count - 1)))
                event.next_retry_at = datetime.now(timezone.utc) + timedelta(
                    seconds=backoff_seconds
                )
                retried += 1
    db.commit()
    return {"processed": processed, "retried": retried, "failed": failed}
