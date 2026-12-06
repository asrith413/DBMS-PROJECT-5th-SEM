from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import Action, Analyst, AuditLog, IncidentAsset, IncidentAssignment, IncidentStatus, Role, User
from app.services.auth_service import hash_password
from app.services.sla_service import calculate_sla_status
from tests.conftest import TEST_PASSWORD, login


def create_incident(context, reporter_headers):
    response = context["client"].post(
        "/incidents",
        headers=reporter_headers,
        json={
            "title": "Suspicious payroll sign-in",
            "description": "An employee submitted credentials to a suspicious payroll page.",
            "type_id": context["incident_type"].type_id,
            "severity_id": context["medium"].severity_id,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def assign(context, admin_headers, incident_id):
    response = context["client"].post(
        "/assignments",
        headers=admin_headers,
        json={
            "incident_id": incident_id,
            "analyst_id": context["analyst_user"].user_id,
            "role": "Primary Analyst",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_incident_creation_creates_audit_record(context, reporter_headers):
    body = create_incident(context, reporter_headers)
    assert body["status"] == "Open"
    record = context["db"].scalar(
        select(AuditLog).where(
            AuditLog.incident_id == body["incident_id"],
            AuditLog.action_type == "INCIDENT_CREATED",
        )
    )
    assert record is not None


def test_incident_assignment_updates_status_workload_and_history(
    context, admin_headers
):
    assignment = assign(context, admin_headers, context["incident"].incident_id)
    context["db"].refresh(context["incident"])
    context["db"].refresh(context["analyst"])
    assert assignment["analyst_id"] == context["analyst_user"].user_id
    assert context["incident"].status == IncidentStatus.ASSIGNED
    assert context["analyst"].workload == 1
    assert context["db"].scalar(select(IncidentAssignment).where(IncidentAssignment.assignment_id == assignment["assignment_id"]))


def test_reassignment_and_unassignment_update_workload_access_and_audit(
    context, admin_headers, analyst_headers, reporter_headers, monkeypatch
):
    client = context["client"]
    db = context["db"]
    outgoing = context["analyst"]
    incoming = Analyst(
        user=User(
            name="Second Analyst",
            email="second.analyst@cims.edu",
            password_hash=hash_password(TEST_PASSWORD),
            role=Role.ANALYST,
        ),
    )
    db.add(incoming)
    db.flush()
    from app.services.normalization_service import sync_analyst_expertise
    sync_analyst_expertise(db, analyst_id=incoming.user_id, expertise_text="Digital forensics")
    db.commit()
    incoming_headers = login(client, incoming.user.email)
    incident_id = context["incident"].incident_id
    admin_id = context["admin"].user_id
    incident_path = f"/incidents/{incident_id}"
    history_path = f"/assignments/incident/{incident_id}"
    first = assign(context, admin_headers, incident_id)
    first_path = f"/assignments/{first['assignment_id']}"
    asset_id = context["asset"].asset_id
    asset_path = f"/assets/{asset_id}"
    assert client.post(
        f"{asset_path}/incidents/{incident_id}", headers=admin_headers,
        json={"impact_type": "Credentials targeted"},
    ).status_code == 201
    assert client.get(incident_path, headers=analyst_headers).status_code == 200
    assert client.get(incident_path, headers=incoming_headers).status_code == 404
    assert client.get(asset_path, headers=analyst_headers).status_code == 200
    replacement_payload = {"analyst_id": incoming.user_id}
    assert client.post(f"{first_path}/reassign", headers=analyst_headers, json=replacement_payload).status_code == 403
    assert client.delete(first_path, headers=analyst_headers).status_code == 403
    assert client.post(
        f"{first_path}/reassign", headers=admin_headers, json={"analyst_id": outgoing.user_id},
    ).status_code == 409

    def fail_audit_write(*args, **kwargs):
        raise IntegrityError("Audit write", {}, RuntimeError("Simulated audit failure"))

    with monkeypatch.context() as patch:
        patch.setattr("app.routers.assignments.create_audit_log", fail_audit_write)
        response = client.post(f"{first_path}/reassign", headers=admin_headers, json=replacement_payload)
        assert response.status_code == 409, response.text
    assert (outgoing.workload, incoming.workload) == (1, 0)
    assert client.get(history_path, headers=admin_headers).json() == [first]
    assert client.get(incident_path, headers=analyst_headers).status_code == 200
    assert client.get(incident_path, headers=incoming_headers).status_code == 404

    response = client.post(f"{first_path}/reassign", headers=admin_headers, json=replacement_payload)
    assert response.status_code == 201, response.text
    replacement = response.json()
    assert replacement["role"] == first["role"]
    assert replacement["ended_at"] is None
    assert (outgoing.workload, incoming.workload) == (0, 1)
    assert client.get(incident_path, headers=incoming_headers).status_code == 200
    assert client.get(asset_path, headers=incoming_headers).status_code == 200
    for path in (incident_path, history_path, asset_path, f"/audit?incident_id={incident_id}"):
        assert client.get(path, headers=analyst_headers).status_code == 404
    for path in ("/incidents", "/assets", "/assignments"):
        assert client.get(path, headers=analyst_headers).json() == []
    assert client.delete(first_path, headers=admin_headers).status_code == 409

    replacement_path = f"/assignments/{replacement['assignment_id']}"
    response = client.delete(replacement_path, headers=admin_headers)
    assert response.status_code == 200, response.text
    assert response.json()["ended_by"] == admin_id
    assert (outgoing.workload, incoming.workload) == (0, 0)
    assert client.get(incident_path, headers=incoming_headers).status_code == 404
    assert client.delete(replacement_path, headers=admin_headers).status_code == 409
    detail = client.get(incident_path, headers=admin_headers).json()
    assert detail["status"] == "Assigned"
    history = client.get(history_path, headers=admin_headers).json()
    assert history == detail["assignments"]
    assert [entry["assignment_id"] for entry in history] == [first["assignment_id"], replacement["assignment_id"]]
    assert all(entry["ended_at"] and entry["ended_by"] == admin_id for entry in history)
    incident = context["incident"]
    db.refresh(incident, ["assignments"])
    sla = calculate_sla_status(incident, now=incident.reported_date + timedelta(hours=9))
    assert sla["response_breached"] is False

    again = assign(context, admin_headers, incident_id)
    assert again["assignment_id"] != first["assignment_id"]
    assert client.get(incident_path, headers=analyst_headers).status_code == 200
    other = create_incident(context, reporter_headers)
    assert client.post("/assignments", headers=admin_headers, json={
        "incident_id": other["incident_id"], "analyst_id": incoming.user_id,
    }).status_code == 201
    for next_status in ("Under Investigation", "In Progress", "Resolved"):
        response = client.patch(incident_path, headers=analyst_headers, json={"status": next_status})
        assert response.status_code == 200, response.text
    assert (outgoing.workload, incoming.workload) == (0, 1)
    assert client.delete(f"/assignments/{again['assignment_id']}", headers=admin_headers).status_code == 409

    records = client.get(f"/audit?incident_id={incident_id}", headers=admin_headers).json()
    events = [event for event in records if event["action_type"] in {"INCIDENT_REASSIGNED", "INCIDENT_UNASSIGNED"}]
    assert [event["action_type"] for event in events] == ["INCIDENT_UNASSIGNED", "INCIDENT_REASSIGNED"]
    assert all(event["performed_by"] == admin_id for event in events)
    assert events[0]["action_data"]["assignment_id"] == replacement["assignment_id"]
    assert events[1]["action_data"]["previous_assignment_id"] == first["assignment_id"]
    assert events[1]["action_data"]["assignment_id"] == replacement["assignment_id"]
    assert client.get("/audit/verify", headers=admin_headers).json()["integrity_valid"] is True


def test_open_incident_cannot_be_marked_assigned_without_assignment(
    context, admin_headers
):
    response = context["client"].patch(
        f"/incidents/{context['incident'].incident_id}",
        headers=admin_headers,
        json={"status": "Assigned"},
    )
    assert response.status_code == 409
    assert "Create an analyst assignment" in response.json()["detail"]


def test_assigned_analyst_can_make_only_valid_status_transition(
    context, admin_headers, analyst_headers
):
    assign(context, admin_headers, context["incident"].incident_id)
    valid = context["client"].patch(
        f"/incidents/{context['incident'].incident_id}",
        headers=analyst_headers,
        json={"status": "Under Investigation"},
    )
    assert valid.status_code == 200, valid.text
    invalid = context["client"].patch(
        f"/incidents/{context['incident'].incident_id}",
        headers=analyst_headers,
        json={"status": "Resolved"},
    )
    assert invalid.status_code == 409


def test_asset_association_uses_junction_table(context, admin_headers):
    response = context["client"].post(
        f"/assets/{context['asset'].asset_id}/incidents/{context['incident'].incident_id}",
        headers=admin_headers,
        json={"impact_type": "Credentials targeted"},
    )
    assert response.status_code == 201, response.text
    link = context["db"].get(
        IncidentAsset, (context["incident"].incident_id, context["asset"].asset_id)
    )
    assert link.impact_type == "Credentials targeted"
    affected = context["client"].get(
        f"/assets/{context['asset'].asset_id}/incidents", headers=admin_headers
    )
    assert affected.status_code == 200, affected.text
    assert affected.json()[0]["incident_id"] == context["incident"].incident_id


def test_assigned_analyst_adds_investigation_action(
    context, admin_headers, analyst_headers
):
    assign(context, admin_headers, context["incident"].incident_id)
    response = context["client"].post(
        f"/actions/incident/{context['incident'].incident_id}",
        headers=analyst_headers,
        json={"description": "Blocked the malicious sender domain."},
    )
    assert response.status_code == 201, response.text
    assert context["db"].scalar(
        select(Action).where(Action.action_id == response.json()["action_id"])
    )


def test_sla_calculation_uses_severity_table_values(context):
    incident = context["incident"]
    incident.severity = context["critical"]
    incident.sla_policy = context["critical"]._active_policy()
    incident.reported_date = datetime.now(timezone.utc) - timedelta(hours=2)
    incident.assignments = []
    result = calculate_sla_status(incident)
    assert result["response_breached"] is True
    assert result["resolution_breached"] is False
    assert 5.9 < result["remaining_resolution_hours"] < 6.1


def test_report_dashboard_and_csv_export(context, admin_headers):
    dashboard = context["client"].get("/reports/dashboard", headers=admin_headers)
    assert dashboard.status_code == 200, dashboard.text
    assert dashboard.json()["total_incidents"] == 1
    assert dashboard.json()["incidents_by_status"] == [{"label": "Open", "count": 1}]
    exported = context["client"].get("/reports/incidents.csv", headers=admin_headers)
    assert exported.status_code == 200, exported.text
    assert "Baseline phishing report" in exported.text
    assert "Phishing" in exported.text
    assert "Test Reporter" in exported.text
