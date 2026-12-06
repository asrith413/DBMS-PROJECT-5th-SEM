from sqlalchemy import select

from app.models import IncidentAssignment, IncidentStatus, IncidentStatusHistory
from tests.conftest import TEST_PASSWORD


def test_resolution_ends_active_assignments_and_preserves_history(
    context, admin_headers, analyst_headers, reporter_headers
):
    client = context["client"]
    db = context["db"]
    incident_id = context["incident"].incident_id
    analyst_id = context["analyst"].user_id

    assign_resp = client.post(
        "/assignments",
        headers=admin_headers,
        json={"incident_id": incident_id, "analyst_id": analyst_id, "role": "Primary Analyst"},
    )
    assert assign_resp.status_code == 201, assign_resp.text
    assert context["analyst"].workload == 1

    for status_value in ("Under Investigation", "In Progress", "Resolved"):
        resp = client.patch(
            f"/incidents/{incident_id}",
            headers=analyst_headers,
            json={"status": status_value},
        )
        assert resp.status_code == 200, resp.text

    db.refresh(context["analyst"])
    assert context["analyst"].workload == 0

    assignment = db.scalar(
        select(IncidentAssignment).where(
            IncidentAssignment.incident_id == incident_id,
            IncidentAssignment.analyst_id == analyst_id,
        )
    )
    assert assignment.ended_at is not None
    assert assignment.ended_by == analyst_id

    # Historical read access on Resolved incident is preserved for the analyst
    assert client.get(f"/incidents/{incident_id}", headers=analyst_headers).status_code == 200

    history_rows = db.scalars(
        select(IncidentStatusHistory)
        .where(IncidentStatusHistory.incident_id == incident_id)
        .order_by(IncidentStatusHistory.history_id)
    ).all()
    assert [row.new_status for row in history_rows] == [
        IncidentStatus.ASSIGNED,
        IncidentStatus.UNDER_INVESTIGATION,
        IncidentStatus.IN_PROGRESS,
        IncidentStatus.RESOLVED,
    ]


def test_one_active_primary_analyst_per_incident_enforced(
    context, admin_headers
):
    from app.models import Analyst, Role, User
    from app.services.auth_service import hash_password

    db = context["db"]
    second_user = User(
        name="Second Analyst",
        email="second.analyst@cims.edu",
        password_hash=hash_password(TEST_PASSWORD),
        role=Role.ANALYST,
        department="SOC",
    )
    db.add(second_user)
    db.flush()
    second_analyst = Analyst(user_id=second_user.user_id, expertise="Network forensics", workload=0)
    db.add(second_analyst)
    db.commit()

    incident_id = context["incident"].incident_id
    first = context["client"].post(
        "/assignments",
        headers=admin_headers,
        json={"incident_id": incident_id, "analyst_id": context["analyst"].user_id, "role": "Primary Analyst"},
    )
    assert first.status_code == 201

    duplicate_primary = context["client"].post(
        "/assignments",
        headers=admin_headers,
        json={"incident_id": incident_id, "analyst_id": second_analyst.user_id, "role": "Primary Analyst"},
    )
    assert duplicate_primary.status_code == 409
