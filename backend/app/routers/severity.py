from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.dependencies import AdminUser, CurrentUser, DatabaseSession
from app.models import Incident, Severity, SlaPolicy
from app.schemas.common import Message
from app.schemas.resources import SeverityCreate, SeverityRead, SeverityUpdate


router = APIRouter(prefix="/severity", tags=["Severity"])


def validate_sla(response_hours: int, resolution_hours: int) -> None:
    if resolution_hours < response_hours:
        raise HTTPException(
            status_code=422,
            detail="Resolution SLA cannot be shorter than response SLA.",
        )


@router.get("", response_model=list[SeverityRead])
def list_severity(_: CurrentUser, db: DatabaseSession) -> list[Severity]:
    items = list(db.scalars(select(Severity)).all())
    items.sort(key=lambda s: s.resolution_sla_hours)
    return items


@router.post("", response_model=SeverityRead, status_code=status.HTTP_201_CREATED)
def create_severity(
    payload: SeverityCreate, current_admin: AdminUser, db: DatabaseSession
) -> Severity:
    item = Severity(level=payload.level)
    db.add(item)
    try:
        db.flush()
        db.add(
            SlaPolicy(
                severity_id=item.severity_id,
                version=1,
                response_hours=payload.response_sla_hours,
                resolution_hours=payload.resolution_sla_hours,
                created_by=current_admin.user_id,
            )
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Severity level already exists.") from None
    db.refresh(item)
    return item


@router.patch("/{severity_id}", response_model=SeverityRead)
def update_severity(
    severity_id: int,
    payload: SeverityUpdate,
    current_admin: AdminUser,
    db: DatabaseSession,
) -> Severity:
    item = db.scalar(
        select(Severity)
        .where(Severity.severity_id == severity_id)
        .with_for_update(of=Severity)
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Severity level not found.")
    values = payload.model_dump(exclude_unset=True)
    if {"response_sla_hours", "resolution_sla_hours"} & values.keys():
        in_use = db.scalar(
            select(Incident.incident_id)
            .where(Incident.severity_id == severity_id)
            .limit(1)
        )
        if in_use:
            raise HTTPException(
                status_code=409,
                detail="SLA hours cannot change after a severity is used by an incident.",
            )
    response = values.get("response_sla_hours", item.response_sla_hours)
    resolution = values.get("resolution_sla_hours", item.resolution_sla_hours)
    validate_sla(response, resolution)
    if "level" in values and values["level"] is not None:
        item.level = values["level"]
    if {"response_sla_hours", "resolution_sla_hours"} & values.keys():
        now = datetime.now(timezone.utc)
        max_ver = max((p.version for p in item.sla_policies), default=0)
        for p in item.sla_policies:
            if p.effective_until is None:
                p.effective_until = now
        db.add(
            SlaPolicy(
                severity_id=item.severity_id,
                version=max_ver + 1,
                response_hours=response,
                resolution_hours=resolution,
                effective_from=now,
                created_by=current_admin.user_id,
            )
        )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Severity update conflicts with existing data.") from None
    db.refresh(item)
    return item


@router.delete("/{severity_id}", response_model=Message)
def delete_severity(severity_id: int, _: AdminUser, db: DatabaseSession) -> Message:
    item = db.get(Severity, severity_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Severity level not found.")
    db.delete(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Severity level is in use.") from None
    return Message(message="Severity level deleted.")
