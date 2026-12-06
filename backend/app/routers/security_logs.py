from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo.collection import Collection
from pymongo.errors import PyMongoError
from sqlalchemy import select

from app.database.mongodb import get_security_logs_collection
from app.dependencies import AdminOrAnalyst, AdminUser, CurrentUser, DatabaseSession
from app.models import EventOutbox, Incident, Role
from app.schemas.security_logs import SecurityLogCreate, SecurityLogRead
from app.services.log_service import insert_security_log, search_security_logs
from app.services.outbox_service import enqueue_outbox_event, process_pending_outbox_events
from app.services.permission_service import (
    load_incident_for_update,
    require_active_incident,
    require_assigned_analyst_or_admin,
    require_incident_access,
)


router = APIRouter(prefix="/security-logs", tags=["Security Logs"])
MongoCollection = Annotated[Collection[dict[str, Any]], Depends(get_security_logs_collection)]


@router.post("", response_model=SecurityLogRead, status_code=status.HTTP_201_CREATED)
def create_security_log(
    payload: SecurityLogCreate,
    current_user: AdminOrAnalyst,
    db: DatabaseSession,
    collection: MongoCollection,
) -> dict[str, Any]:
    incident = load_incident_for_update(db, payload.incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    require_assigned_analyst_or_admin(db, incident, current_user)
    require_active_incident(incident)
    try:
        created = insert_security_log(collection, payload)
        enqueue_outbox_event(
            db,
            aggregate_type="security_log",
            aggregate_id=payload.incident_id,
            event_type="SECURITY_LOG_CREATED",
            payload={**created, "timestamp": created["timestamp"].isoformat()},
            idempotency_key=created["log_id"],
            status="PROCESSED",
        )
        db.commit()
        return created
    except PyMongoError as error:
        from uuid import uuid4

        log_id = str(uuid4())
        doc = payload.model_dump(mode="python")
        doc["log_id"] = log_id
        enqueue_outbox_event(
            db,
            aggregate_type="security_log",
            aggregate_id=payload.incident_id,
            event_type="SECURITY_LOG_CREATED",
            payload={**doc, "timestamp": doc["timestamp"].isoformat()},
            idempotency_key=log_id,
            status="PENDING",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"MongoDB temporarily unavailable; queued in transactional outbox ({type(error).__name__}).",
        ) from None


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
    return process_pending_outbox_events(db, collection)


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
