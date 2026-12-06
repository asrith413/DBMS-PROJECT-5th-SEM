from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import joinedload

from app.dependencies import AdminOrAnalyst, AdminUser, DatabaseSession
from app.models import (
    Analyst,
    Incident,
    IncidentAssignment,
    IncidentStatus,
    IncidentStatusHistory,
    Role,
)
from app.models.entities import utc_now
from app.schemas.resources import AssignmentCreate, AssignmentRead, AssignmentReassign
from app.services.audit_service import create_audit_log
from app.services.incident_service import serialize_assignment
from app.services.normalization_service import resolve_assignment_role_id
from app.services.recommendation_service import recommend_analysts_for_incident
from app.services.permission_service import (
    load_incident_for_update,
    require_active_incident,
    require_assigned_analyst_or_admin,
)


router = APIRouter(prefix="/assignments", tags=["Assignments"])


def ensure_no_active_assignment(db: DatabaseSession, incident_id: int, analyst_id: int) -> None:
    duplicate = db.scalar(
        select(IncidentAssignment.assignment_id).where(
            IncidentAssignment.incident_id == incident_id,
            IncidentAssignment.analyst_id == analyst_id,
            IncidentAssignment.ended_at.is_(None),
        )
    )
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="Analyst is already assigned to this incident.")


def load_active_assignment_for_update(db: DatabaseSession, assignment_id: int) -> IncidentAssignment:
    incident_id = db.scalar(
        select(IncidentAssignment.incident_id).where(IncidentAssignment.assignment_id == assignment_id)
    )
    incident = load_incident_for_update(db, incident_id) if incident_id is not None else None
    if incident is None:
        raise HTTPException(status_code=404, detail="Assignment not found.")
    require_active_incident(incident)
    assignment = db.get(IncidentAssignment, assignment_id, populate_existing=True)
    if assignment is None:
        raise HTTPException(status_code=404, detail="Assignment not found.")
    if assignment.ended_at is not None:
        raise HTTPException(status_code=409, detail="Assignment has already ended.")
    return assignment


@router.post("", response_model=AssignmentRead, status_code=status.HTTP_201_CREATED)
def assign_incident(
    payload: AssignmentCreate,
    current_admin: AdminUser,
    db: DatabaseSession,
) -> AssignmentRead:
    incident = load_incident_for_update(db, payload.incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    if incident.status in (IncidentStatus.RESOLVED, IncidentStatus.CLOSED):
        raise HTTPException(status_code=409, detail="Resolved or closed incidents cannot be assigned.")
    analyst = db.scalar(
        select(Analyst)
        .options(joinedload(Analyst.user))
        .where(Analyst.user_id == payload.analyst_id)
        .with_for_update(of=Analyst)
    )
    if analyst is None:
        raise HTTPException(status_code=404, detail="Analyst not found.")
    ensure_no_active_assignment(db, incident.incident_id, analyst.user_id)

    role_name = payload.role.strip()
    role_id = resolve_assignment_role_id(db, role_name=role_name)
    if role_name == "Primary Analyst":
        existing_primary = db.scalar(
            select(IncidentAssignment.assignment_id)
            .where(
                IncidentAssignment.incident_id == incident.incident_id,
                IncidentAssignment.ended_at.is_(None),
                IncidentAssignment.role_id == role_id,
            )
            .limit(1)
        )
        if existing_primary is not None:
            raise HTTPException(
                status_code=409,
                detail="This incident already has an active Primary Analyst.",
            )
    assignment = IncidentAssignment(
        incident_id=incident.incident_id,
        analyst_id=analyst.user_id,
        role_id=role_id,
    )
    db.add(assignment)
    try:
        # Flush the new assignment before transitioning Open -> Assigned so
        # PostgreSQL's trg_validate_incident_transition trigger sees it.
        db.flush()
        old_status = incident.status
        if incident.status == IncidentStatus.OPEN:
            incident.status = IncidentStatus.ASSIGNED
        db.flush()
        if old_status != incident.status:
            db.add(
                IncidentStatusHistory(
                    incident_id=incident.incident_id,
                    old_status=old_status,
                    new_status=incident.status,
                    changed_by=current_admin.user_id,
                    reason=f"Assigned analyst {analyst.user.name} ({assignment.role})",
                )
            )
        create_audit_log(
            db,
            incident_id=incident.incident_id,
            performed_by=current_admin.user_id,
            action_type="INCIDENT_ASSIGNED",
            action_data={
                "analyst_id": analyst.user_id,
                "analyst_name": analyst.user.name,
                "role": assignment.role,
                "old_status": old_status.value,
                "new_status": incident.status.value,
            },
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Unable to create assignment.") from None
    db.refresh(assignment)
    return serialize_assignment(assignment)


@router.post("/{assignment_id}/reassign", response_model=AssignmentRead, status_code=201)
def reassign_incident(
    assignment_id: int,
    payload: AssignmentReassign,
    current_admin: AdminUser,
    db: DatabaseSession,
) -> AssignmentRead:
    previous = load_active_assignment_for_update(db, assignment_id)
    ensure_no_active_assignment(db, previous.incident_id, payload.analyst_id)
    # Lock both analysts in the same order as incident resolution.
    analysts = {
        item.user_id: item
        for item in db.scalars(
            select(Analyst)
            .where(Analyst.user_id.in_((previous.analyst_id, payload.analyst_id)))
            .order_by(Analyst.user_id)
            .with_for_update(of=Analyst)
        )
    }
    target = analysts.get(payload.analyst_id)
    if target is None:
        raise HTTPException(status_code=404, detail="Analyst not found.")

    ended_at = utc_now()
    previous.ended_at = ended_at
    previous.ended_by = current_admin.user_id
    role_id = resolve_assignment_role_id(
        db, role_id=(None if payload.role else previous.role_id), role_name=payload.role
    )
    replacement = IncidentAssignment(
        incident_id=previous.incident_id,
        analyst=target,
        assigned_date=ended_at,
        role_id=role_id,
    )
    db.add(replacement)
    try:
        db.flush()
        create_audit_log(
            db,
            incident_id=previous.incident_id,
            performed_by=current_admin.user_id,
            action_type="INCIDENT_REASSIGNED",
            action_data={
                "previous_assignment_id": previous.assignment_id,
                "previous_analyst_id": previous.analyst_id,
                "assignment_id": replacement.assignment_id,
                "analyst_id": replacement.analyst_id,
                "role": replacement.role,
            },
            timestamp=ended_at,
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Unable to reassign incident.") from None
    return serialize_assignment(replacement)


@router.delete("/{assignment_id}", response_model=AssignmentRead)
def unassign_incident(
    assignment_id: int, current_admin: AdminUser, db: DatabaseSession
) -> AssignmentRead:
    assignment = load_active_assignment_for_update(db, assignment_id)
    analyst = db.scalar(
        select(Analyst).where(Analyst.user_id == assignment.analyst_id).with_for_update(of=Analyst)
    )
    ended_at = utc_now()
    assignment.ended_at = ended_at
    assignment.ended_by = current_admin.user_id
    try:
        create_audit_log(
            db,
            incident_id=assignment.incident_id,
            performed_by=current_admin.user_id,
            action_type="INCIDENT_UNASSIGNED",
            action_data={"assignment_id": assignment.assignment_id, "analyst_id": assignment.analyst_id},
            timestamp=ended_at,
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Unable to unassign analyst.") from None
    return serialize_assignment(assignment)


@router.get("", response_model=list[AssignmentRead])
def list_assignments(
    current_user: AdminOrAnalyst, db: DatabaseSession
) -> list[AssignmentRead]:
    query = select(IncidentAssignment).options(
        joinedload(IncidentAssignment.analyst).joinedload(Analyst.user)
    )
    if current_user.role == Role.ANALYST:
        query = query.where(
            IncidentAssignment.analyst_id == current_user.user_id,
            IncidentAssignment.ended_at.is_(None),
        )
    query = query.order_by(IncidentAssignment.assigned_date.desc(), IncidentAssignment.assignment_id.desc())
    return [serialize_assignment(item) for item in db.scalars(query).all()]


@router.get("/recommend/{incident_id}")
def recommend_analysts(
    incident_id: int, _: AdminUser, db: DatabaseSession
) -> dict[str, object]:
    incident = db.scalar(
        select(Incident)
        .options(joinedload(Incident.incident_type))
        .where(Incident.incident_id == incident_id)
    )
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    return recommend_analysts_for_incident(db, incident)


@router.get("/incident/{incident_id}", response_model=list[AssignmentRead])
def list_incident_assignments(
    incident_id: int, current_user: AdminOrAnalyst, db: DatabaseSession
) -> list[AssignmentRead]:
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found.")
    require_assigned_analyst_or_admin(db, incident, current_user)
    query = (
        select(IncidentAssignment)
        .options(joinedload(IncidentAssignment.analyst).joinedload(Analyst.user))
        .where(IncidentAssignment.incident_id == incident_id)
        .order_by(IncidentAssignment.assigned_date, IncidentAssignment.assignment_id)
    )
    return [serialize_assignment(item) for item in db.scalars(query).all()]
