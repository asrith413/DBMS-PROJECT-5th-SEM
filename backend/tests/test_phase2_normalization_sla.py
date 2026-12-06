from datetime import datetime, timedelta, timezone

from app.models import Incident, SlaPolicy
from app.services.sla_service import as_utc, calculate_sla_status


def test_temporal_sla_policy_preserves_historical_incident_targets(context):
    db = context["db"]
    incident = context["incident"]
    severity = incident.severity

    v1 = SlaPolicy(
        severity_id=severity.severity_id,
        version=1,
        response_hours=8,
        resolution_hours=72,
        effective_from=datetime.now(timezone.utc) - timedelta(days=30),
        effective_until=datetime.now(timezone.utc) - timedelta(days=1),
    )
    v2 = SlaPolicy(
        severity_id=severity.severity_id,
        version=2,
        response_hours=2,
        resolution_hours=12,
        effective_from=datetime.now(timezone.utc) - timedelta(days=1),
        effective_until=None,
    )
    db.add_all([v1, v2])
    db.flush()

    incident.sla_policy_id = v1.policy_id
    db.commit()
    db.refresh(incident)

    sla = calculate_sla_status(incident, now=incident.reported_date + timedelta(hours=5))
    assert sla["response_breached"] is False
    assert sla["resolution_deadline"] == as_utc(incident.reported_date) + timedelta(hours=72)
