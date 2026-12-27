from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from pymongo.collection import Collection
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.database.mongodb import get_security_logs_collection
from app.dependencies import AdminOrAnalyst, AdminUser, CurrentUser, DatabaseSession
from app.models import EventOutbox, Incident, Role
from app.schemas.security_logs import SecurityLogCreate, SecurityLogCreated, SecurityLogRead
from app.services.log_service import build_security_log, search_security_logs
from app.services.outbox_service import (
    deliver_outbox_event,
    enqueue_outbox_event,
    process_pending_outbox_events,
)
from app.services.permission_service import (
    load_incident_for_update,
    require_active_incident,
    require_assigned_analyst_or_admin,
    require_incident_access,
)


router = APIRouter(prefix="/security-logs", tags=["Security Logs"])
MongoCollection = Annotated[Collection[dict[str, Any]], Depends(get_security_logs_collection)]
KEY_REUSED = "This Idempotency-Key was already used for a different log."


def _same_log(event: EventOutbox, payload: SecurityLogCreate) -> bool:
    stored = SecurityLogCreate.model_validate(
        {k: v for k, v in event.payload.items() if k in SecurityLogCreate.model_fields}
    )
    return all(getattr(stored, name) == getattr(payload, name) for name in payload.model_fields_set)


@router.post(
    "",
    response_model=SecurityLogCreated,
    status_code=status.HTTP_201_CREATED,
    responses={202: {"model": SecurityLogCreated, "description": "Saved; waiting for MongoDB"}},
)
def create_security_log(
    payload: SecurityLogCreate,
    current_user: AdminOrAnalyst,
    db: DatabaseSession,
    collection: MongoCollection,
    response: Response,
    idempotency_key: Annotated[UUID | None, Header()] = None,
) -> dict[str, Any]:
    """Commit the log to the PostgreSQL outbox, then deliver it to MongoDB."""
    incident = load_incident_for_update(db, payload.incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    require_assigned_analyst_or_admin(db, incident, current_user)

    event = None
    if idempotency_key is not None:
        event = db.scalar(
            select(EventOutbox).where(EventOutbox.idempotency_key == str(idempotency_key))
        )
        if event is not None and not _same_log(event, payload):
            raise HTTPException(status_code=409, detail=KEY_REUSED)
    if event is None:
        require_active_incident(incident)
        try:
            document = build_security_log(payload)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from None
        try:
            event = enqueue_outbox_event(
                db,
                aggregate_type="security_log",
                aggregate_id=payload.incident_id,
                event_type="SECURITY_LOG_CREATED",
                payload={**document, "timestamp": document["timestamp"].isoformat()},
                idempotency_key=str(idempotency_key) if idempotency_key else document["log_id"],
            )
        except IntegrityError:  # the same key was used at the same moment elsewhere
            db.rollback()
            raise HTTPException(status_code=409, detail=KEY_REUSED) from None
    # From here on the log is safe, whatever happens to MongoDB.
    db.commit()

    delivered = event.status == "PROCESSED" or deliver_outbox_event(db, event, collection)
    if not delivered:
        response.status_code = status.HTTP_202_ACCEPTED
    return {**event.payload, "delivery_status": "stored" if delivered else "queued"}


@router.get("/outbox")
def list_outbox_events(
    _: AdminUser,
    db: DatabaseSession,
    limit: int = Query(default=50, ge=1, le=200),
) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(EventOutbox).order_by(EventOutbox.event_id.desc()).limit(limit)
    ).all()
    return [
        {
            "event_id": row.event_id,
            "aggregate_type": row.aggregate_type,
            "aggregate_id": row.aggregate_id,
            "event_type": row.event_type,
            "idempotency_key": row.idempotency_key,
            "status": row.status,
            "retry_count": row.retry_count,
            "created_at": row.created_at.isoformat(),
            "processed_at": row.processed_at.isoformat() if row.processed_at else None,
            "last_error": row.last_error,
        }
        for row in rows
    ]


@router.post("/outbox/process")
def trigger_outbox_processing(
    _: AdminUser,
    db: DatabaseSession,
    collection: MongoCollection,
) -> dict[str, int]:
    """Retry everything undelivered now, including events that had given up."""
    return process_pending_outbox_events(db, collection, retry_all_now=True)


@router.get("", response_model=list[SecurityLogRead])
def list_security_logs(
    current_user: CurrentUser,
    db: DatabaseSession,
    collection: MongoCollection,
    incident_id: int | None = Query(default=None, gt=0),
    source: str | None = Query(default=None, max_length=100),
    severity: str | None = Query(default=None, max_length=20),
    event_type: str | None = Query(default=None, max_length=100),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[dict[str, Any]]:
    if current_user.role != Role.ADMIN:
        if current_user.role != Role.ANALYST:
            raise HTTPException(status_code=403, detail="Security logs require analyst access.")
        if incident_id is None:
            raise HTTPException(
                status_code=422,
                detail="Analysts must filter security logs by an assigned incident_id.",
            )
    if incident_id is not None:
        incident = db.get(Incident, incident_id)
        if incident is None:
            raise HTTPException(status_code=404, detail="Incident not found.")
        require_incident_access(db, incident, current_user)
    return search_security_logs(
        collection,
        incident_id=incident_id,
        source=source,
        severity=severity,
        event_type=event_type,
        search=search,
        limit=limit,
    )


@router.get("/incident/{incident_id}", response_model=list[SecurityLogRead])
def incident_security_logs(
    incident_id: int,
    current_user: CurrentUser,
    db: DatabaseSession,
    collection: MongoCollection,
) -> list[dict[str, Any]]:
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    if current_user.role == Role.REPORTER:
        raise HTTPException(status_code=403, detail="Security logs require analyst access.")
    require_incident_access(db, incident, current_user)
    return search_security_logs(collection, incident_id=incident_id)
