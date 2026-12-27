from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import Analyst, Incident, IncidentAssignment, IncidentStatus
from app.services.normalization_service import compute_workload_map


DEFAULT_WEIGHTS = {
    "expertise": 0.45,
    "availability": 0.30,
    "performance": 0.15,
    "experience": 0.10,
}


def recommend_analysts_for_incident(
    db: Session,
    incident: Incident,
    *,
    weights: dict[str, float] | None = None,
    max_capacity: int = 5,
) -> dict[str, Any]:
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    analysts = db.scalars(select(Analyst).options(joinedload(Analyst.user))).all()
    if not analysts:
        return {"incident_id": incident.incident_id, "weights": w, "candidates": []}

    active_ids = set(
        db.scalars(
            select(IncidentAssignment.analyst_id).where(
                IncidentAssignment.incident_id == incident.incident_id,
                IncidentAssignment.ended_at.is_(None),
            )
        ).all()
    )

    type_tokens = set((incident.incident_type.name or "").lower().split())
    title_tokens = set((incident.title or "").lower().split())
    target_tokens = type_tokens | title_tokens

    # Aggregate historical resolved & similar-type counts per analyst via SQL
    resolved_counts = dict(
        db.execute(
            select(IncidentAssignment.analyst_id, func.count(Incident.incident_id))
            .join(Incident, Incident.incident_id == IncidentAssignment.incident_id)
            .where(Incident.status.in_([IncidentStatus.RESOLVED, IncidentStatus.CLOSED]))
            .group_by(IncidentAssignment.analyst_id)
        ).all()
    )
    similar_counts = dict(
        db.execute(
            select(IncidentAssignment.analyst_id, func.count(Incident.incident_id))
            .join(Incident, Incident.incident_id == IncidentAssignment.incident_id)
            .where(Incident.type_id == incident.type_id)
            .group_by(IncidentAssignment.analyst_id)
        ).all()
    )
    max_resolved = max(resolved_counts.values(), default=1) or 1
    max_similar = max(similar_counts.values(), default=1) or 1
    workload_map = compute_workload_map(db)

    candidates = []
    for analyst in analysts:
        exp_tokens = set((analyst.expertise or "").lower().replace(",", " ").split())
        overlap = len(exp_tokens & target_tokens)
        expertise_match = min(1.0, overlap / max(1, min(3, len(type_tokens) + 1)))
        if overlap == 0 and any(tok in (analyst.expertise or "").lower() for tok in type_tokens):
            expertise_match = 0.75

        active_workload = workload_map.get(analyst.user_id, 0)
        availability = max(0.0, min(1.0, (max_capacity - active_workload) / max(1, max_capacity)))
        performance = min(1.0, (resolved_counts.get(analyst.user_id, 0) / max_resolved) if resolved_counts else 0.5)
        experience = min(1.0, similar_counts.get(analyst.user_id, 0) / max_similar) if similar_counts else 0.0

        score = (
            w["expertise"] * expertise_match
            + w["availability"] * availability
            + w["performance"] * performance
            + w["experience"] * experience
        )
        candidates.append(
            {
                "analyst_id": analyst.user_id,
                "name": analyst.user.name,
                "email": analyst.user.email,
                "expertise": analyst.expertise,
                "active_workload": active_workload,
                "already_assigned": analyst.user_id in active_ids,
                "score": round(score, 4),
                "factors": {
                    "expertise_match": round(expertise_match, 3),
                    "availability": round(availability, 3),
                    "performance": round(performance, 3),
                    "similar_experience": round(experience, 3),
                },
                "explanation": (
                    f"Expertise overlap={round(expertise_match * 100)}%, "
                    f"Capacity={max(0, max_capacity - active_workload)}/{max_capacity}, "
                    f"Resolved={resolved_counts.get(analyst.user_id, 0)}, "
                    f"Similar type={similar_counts.get(analyst.user_id, 0)}"
                ),
            }
        )

    candidates.sort(key=lambda item: (-item["score"], item["active_workload"], item["analyst_id"]))
    return {"incident_id": incident.incident_id, "weights": w, "candidates": candidates}
