from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    AnalystExpertise,
    AssetType,
    AssignmentRole,
    Department,
    Expertise,
    Incident,
    IncidentAssignment,
    IncidentStatus,
    SlaPolicy,
)


def resolve_department_id(
    db: Session,
    *,
    department_id: int | None = None,
    department_name: str | None = None,
) -> int | None:
    if department_id is not None:
        return department_id
    cleaned = (department_name or "").strip()
    if not cleaned:
        return None
    existing = db.scalar(select(Department).where(Department.department_name == cleaned))
    if existing is not None:
        return existing.department_id
    dept = Department(department_name=cleaned, description=f"{cleaned} department")
    db.add(dept)
    db.flush()
    return dept.department_id


def resolve_asset_type_id(
    db: Session,
    *,
    asset_type_id: int | None = None,
    type_name: str | None = None,
) -> int:
    if asset_type_id is not None:
        return asset_type_id
    cleaned = (type_name or "").strip() or "Unspecified"
    existing = db.scalar(select(AssetType).where(AssetType.type_name == cleaned))
    if existing is not None:
        return existing.asset_type_id
    asset_type = AssetType(type_name=cleaned, description=f"{cleaned} asset category")
    db.add(asset_type)
    db.flush()
    return asset_type.asset_type_id


def resolve_assignment_role_id(
    db: Session,
    *,
    role_id: int | None = None,
    role_name: str | None = None,
) -> int:
    if role_id is not None:
        return role_id
    cleaned = (role_name or "").strip() or "Primary Analyst"
    existing = db.scalar(select(AssignmentRole).where(AssignmentRole.role_name == cleaned))
    if existing is not None:
        return existing.role_id
    role = AssignmentRole(role_name=cleaned, description=f"{cleaned} assignment role")
    db.add(role)
    db.flush()
    return role.role_id


def sync_analyst_expertise(
    db: Session,
    *,
    analyst_id: int,
    expertise_text: str | None = None,
    expertise_ids: list[int] | None = None,
) -> None:
    """Replace analyst_expertise links from normalized IDs or legacy comma/phrase text."""
    target_ids: list[int] = []
    if expertise_ids is not None:
        target_ids = list(dict.fromkeys(expertise_ids))
    elif expertise_text is not None:
        tokens = [part.strip() for part in expertise_text.split(",") if part.strip()]
        if not tokens and expertise_text.strip():
            tokens = [expertise_text.strip()]
        for token in tokens:
            exp = db.scalar(select(Expertise).where(Expertise.expertise_name == token))
            if exp is None:
                exp = Expertise(expertise_name=token, description=f"{token} specialization")
                db.add(exp)
                db.flush()
            if exp.expertise_id not in target_ids:
                target_ids.append(exp.expertise_id)

    if not target_ids and expertise_ids is None and expertise_text is None:
        return

    existing_links = list(
        db.scalars(select(AnalystExpertise).where(AnalystExpertise.analyst_id == analyst_id)).all()
    )
    existing_by_id = {link.expertise_id: link for link in existing_links}
    for exp_id, link in existing_by_id.items():
        if exp_id not in target_ids:
            db.delete(link)
    for exp_id in target_ids:
        if exp_id not in existing_by_id:
            db.add(
                AnalystExpertise(
                    analyst_id=analyst_id,
                    expertise_id=exp_id,
                    proficiency_level=None,
                    years_of_experience=None,
                )
            )
    db.flush()


def get_active_sla_policy_id(db: Session, severity_id: int) -> int:
    policy = db.scalar(
        select(SlaPolicy)
        .where(SlaPolicy.severity_id == severity_id, SlaPolicy.effective_until.is_(None))
        .order_by(SlaPolicy.version.desc())
    )
    if policy is None:
        policy = db.scalar(
            select(SlaPolicy)
            .where(SlaPolicy.severity_id == severity_id)
            .order_by(SlaPolicy.version.desc())
        )
    if policy is not None:
        return policy.policy_id
    # Fallback policy creation only if a severity was created without an SLA policy
    default_policy = SlaPolicy(
        severity_id=severity_id,
        version=1,
        response_hours=24,
        resolution_hours=72,
    )
    db.add(default_policy)
    db.flush()
    return default_policy.policy_id


def compute_analyst_workload(db: Session, analyst_id: int) -> int:
    count = db.scalar(
        select(func.count(IncidentAssignment.assignment_id))
        .join(Incident, Incident.incident_id == IncidentAssignment.incident_id)
        .where(
            IncidentAssignment.analyst_id == analyst_id,
            IncidentAssignment.ended_at.is_(None),
            Incident.status.notin_([IncidentStatus.RESOLVED, IncidentStatus.CLOSED]),
        )
    )
    return int(count or 0)


def compute_workload_map(db: Session) -> dict[int, int]:
    rows = db.execute(
        select(IncidentAssignment.analyst_id, func.count(IncidentAssignment.assignment_id))
        .join(Incident, Incident.incident_id == IncidentAssignment.incident_id)
        .where(
            IncidentAssignment.ended_at.is_(None),
            Incident.status.notin_([IncidentStatus.RESOLVED, IncidentStatus.CLOSED]),
        )
        .group_by(IncidentAssignment.analyst_id)
    ).all()
    return {int(analyst_id): int(cnt) for analyst_id, cnt in rows}
