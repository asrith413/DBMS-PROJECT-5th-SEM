from fastapi import HTTPException, status
from sqlalchemy import ColumnElement, exists, or_, select, true
from sqlalchemy.orm import Session

from app.models import (
    Incident,
    IncidentAsset,
    IncidentAssignment,
    IncidentStatus,
    Role,
    User,
)


def analyst_is_assigned(db: Session, incident_id: int, analyst_id: int) -> bool:
    return bool(
        db.scalar(
            select(
                exists().where(
                    IncidentAssignment.incident_id == incident_id,
                    IncidentAssignment.analyst_id == analyst_id,
                    IncidentAssignment.ended_at.is_(None),
                )
            )
        )
    )


def analyst_has_historical_assignment(db: Session, incident_id: int, analyst_id: int) -> bool:
    return bool(
        db.scalar(
            select(
                exists().where(
                    IncidentAssignment.incident_id == incident_id,
                    IncidentAssignment.analyst_id == analyst_id,
                )
            )
        )
    )


def can_view_incident(db: Session, incident: Incident, user: User) -> bool:
    if user.role == Role.ADMIN:
        return True
    if user.role == Role.REPORTER:
        return incident.reported_by == user.user_id
    if incident.status in (IncidentStatus.RESOLVED, IncidentStatus.CLOSED):
        return analyst_has_historical_assignment(db, incident.incident_id, user.user_id)
    return analyst_is_assigned(db, incident.incident_id, user.user_id)


def visible_incidents(user: User) -> ColumnElement[bool]:
    """can_view_incident as a WHERE condition. Matches the p_incidents_rbac policy."""
    if user.role == Role.ADMIN:
        return true()
    if user.role == Role.REPORTER:
        return Incident.reported_by == user.user_id
    return exists().where(
        IncidentAssignment.incident_id == Incident.incident_id,
        IncidentAssignment.analyst_id == user.user_id,
        or_(
            IncidentAssignment.ended_at.is_(None),
            Incident.status.in_([IncidentStatus.RESOLVED, IncidentStatus.CLOSED]),
        ),
    )


def require_incident_access(db: Session, incident: Incident, user: User) -> None:
    if not can_view_incident(db, incident, user):
        # Do not reveal whether an inaccessible incident exists.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Incident not found.")


def require_assigned_analyst_or_admin(
    db: Session, incident: Incident, user: User
) -> None:
    if user.role == Role.ADMIN:
        return
    if user.role != Role.ANALYST:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found.",
        )
    has_access = (
        analyst_has_historical_assignment(db, incident.incident_id, user.user_id)
        if incident.status in (IncidentStatus.RESOLVED, IncidentStatus.CLOSED)
        else analyst_is_assigned(db, incident.incident_id, user.user_id)
    )
    if not has_access:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found.",
        )


def require_active_incident(incident: Incident) -> None:
    if incident.status in (IncidentStatus.RESOLVED, IncidentStatus.CLOSED):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Resolved or closed incidents cannot be modified.",
        )


def load_incident_for_update(db: Session, incident_id: int) -> Incident | None:
    return db.scalar(
        select(Incident)
        .where(Incident.incident_id == incident_id)
        .with_for_update(of=Incident)
    )


def analyst_can_access_asset(db: Session, asset_id: int, analyst_id: int) -> bool:
    return bool(
        db.scalar(
            select(
                exists().where(
                    IncidentAsset.asset_id == asset_id,
                    IncidentAssignment.incident_id == IncidentAsset.incident_id,
                    IncidentAssignment.analyst_id == analyst_id,
                    IncidentAssignment.ended_at.is_(None),
                )
            )
        )
    )


def require_asset_access(db: Session, asset_id: int, user: User) -> None:
    if user.role == Role.ADMIN:
        return
    if user.role != Role.ANALYST or not analyst_can_access_asset(
        db, asset_id, user.user_id
    ):
        raise HTTPException(status_code=404, detail="Asset not found.")
