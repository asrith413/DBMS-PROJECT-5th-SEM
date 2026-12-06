from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Analyst,
    Incident,
    IncidentAssignment,
    IncidentStatus,
    IncidentStatusHistory,
)
from app.schemas.incidents import IncidentDetail, IncidentRead
from app.schemas.resources import AssignmentRead
from app.services.audit_service import create_audit_log
from app.services.sla_service import as_utc, calculate_sla_status


VALID_STATUS_TRANSITIONS: dict[IncidentStatus, IncidentStatus] = {
    IncidentStatus.OPEN: IncidentStatus.ASSIGNED,
    IncidentStatus.ASSIGNED: IncidentStatus.UNDER_INVESTIGATION,
    IncidentStatus.UNDER_INVESTIGATION: IncidentStatus.IN_PROGRESS,
    IncidentStatus.IN_PROGRESS: IncidentStatus.RESOLVED,
    IncidentStatus.RESOLVED: IncidentStatus.CLOSED,
}


def change_incident_status(
    db: Session,
    incident: Incident,
    new_status: IncidentStatus,
    performed_by: int,
) -> None:
    old_status = incident.status
    if old_status == new_status:
        return
    expected = VALID_STATUS_TRANSITIONS.get(old_status)
    if expected != new_status:
        expected_text = expected.value if expected else "no further status"
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invalid status transition. From {old_status.value}, expected {expected_text}.",
        )
    if new_status == IncidentStatus.ASSIGNED and not any(
        item.ended_at is None for item in incident.assignments
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Create an analyst assignment to move an Open incident to Assigned.",
        )

    now = datetime.now(timezone.utc)
    incident.status = new_status
    if new_status == IncidentStatus.RESOLVED:
        incident.resolved_date = now
        active_assignments = [item for item in incident.assignments if item.ended_at is None]
        analyst_ids = {item.analyst_id for item in active_assignments}
        for item in active_assignments:
            item.ended_at = now
            item.ended_by = performed_by
        if analyst_ids:
            analysts = db.scalars(
                select(Analyst)
                .where(Analyst.user_id.in_(analyst_ids))
                .order_by(Analyst.user_id)
                .with_for_update()
            ).all()
            for analyst in analysts:
                analyst.workload = max(0, analyst.workload - 1)

    db.add(
        IncidentStatusHistory(
            incident_id=incident.incident_id,
            old_status=old_status,
            new_status=new_status,
            changed_by=performed_by,
            reason=f"Workflow transition from {old_status.value} to {new_status.value}",
            changed_at=now,
        )
    )

    create_audit_log(
        db,
        incident_id=incident.incident_id,
        performed_by=performed_by,
        action_type=("INCIDENT_RESOLVED" if new_status == IncidentStatus.RESOLVED else "STATUS_CHANGED"),
        action_data={"old_status": old_status.value, "new_status": new_status.value},
    )


def serialize_assignment(item: IncidentAssignment) -> AssignmentRead:
    return AssignmentRead(
        assignment_id=item.assignment_id,
        incident_id=item.incident_id,
        analyst_id=item.analyst_id,
        assigned_date=item.assigned_date,
        role=item.role,
        analyst_name=item.analyst.user.name,
        ended_at=item.ended_at,
        ended_by=item.ended_by,
    )


def serialize_incident(
    incident: Incident,
    *,
    include_details: bool = False,
    include_sensitive_details: bool = True,
) -> IncidentRead | IncidentDetail:
    base_data = {
        "incident_id": incident.incident_id,
        "title": incident.title,
        "description": incident.description,
        "status": incident.status,
        "reported_date": incident.reported_date,
        "resolved_date": incident.resolved_date,
        "incident_type": incident.incident_type,
        "severity": incident.severity,
        "reporter": incident.reporter,
        "sla": calculate_sla_status(incident),
    }
    if not include_details:
        return IncidentRead.model_validate(base_data)

    if not include_sensitive_details:
        base_data.update(
            {"assignments": [], "assets": [], "actions": [], "threat_actors": []}
        )
        return IncidentDetail.model_validate(base_data)

    base_data.update(
        {
            "assignments": [
                serialize_assignment(assignment)
                for assignment in sorted(
                    incident.assignments,
                    key=lambda item: (as_utc(item.assigned_date), item.assignment_id),
                )
            ],
            "assets": incident.asset_links,
            "actions": sorted(incident.actions, key=lambda item: item.action_date),
            "threat_actors": incident.threat_actor_links,
        }
    )
    return IncidentDetail.model_validate(base_data)
