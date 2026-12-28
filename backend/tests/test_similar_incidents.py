from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models import Action, Incident, IncidentAssignment, IncidentStatus
from app.services.normalization_service import resolve_assignment_role_id
from app.services.permission_service import can_view_incident, visible_incidents
from app.services.similarity_service import rank_by_similarity


NOW = datetime.now(timezone.utc)


@pytest.fixture()
def cases(context):
    """The baseline incident, two resolved look-alikes and an unrelated incident."""
    db = context["db"]
    analyst_id = context["analyst"].user_id
    role_id = resolve_assignment_role_id(db)

    def add(title, description, status, reporter, assigned=None):
        finished = status in (IncidentStatus.RESOLVED, IncidentStatus.CLOSED)
        incident = Incident(
            title=title,
            description=description,
            type_id=context["incident_type"].type_id,
            severity_id=context["medium"].severity_id,
            sla_policy_id=context["incident"].sla_policy_id,
            reported_by=context[reporter].user_id,
            status=status,
            reported_date=NOW - timedelta(hours=10),
            resolved_date=NOW - timedelta(hours=4) if finished else None,
        )
        db.add(incident)
        db.flush()
        if assigned:
            db.add(
                IncidentAssignment(
                    incident_id=incident.incident_id,
                    analyst_id=analyst_id,
                    role_id=role_id,
                    assigned_date=NOW - timedelta(hours=9),
                    ended_at=NOW if assigned == "ended" else None,
                    ended_by=analyst_id if assigned == "ended" else None,
                )
            )
        return incident

    look_alike = "A finance user received a credential harvesting email."
    made = {
        "handled": add("Finance phishing report", look_alike, IncidentStatus.RESOLVED, "admin", "ended"),
        "hidden": add("Finance phishing message", look_alike, IncidentStatus.CLOSED, "admin"),
        "removed": add("Finance phishing again", look_alike, IncidentStatus.ASSIGNED, "admin", "ended"),
        "unrelated": add("Printer jam", "Zebra stripes quilt xylophone.", IncidentStatus.OPEN, "reporter", "active"),
    }
    db.add(
        IncidentAssignment(
            incident_id=context["incident"].incident_id, analyst_id=analyst_id, role_id=role_id
        )
    )
    for hours, text in ((6, "Collected the email headers."), (5, "Blocked the sender domain.")):
        db.add(
            Action(
                incident_id=made["handled"].incident_id,
                performed_by=analyst_id,
                description=text,
                action_date=NOW - timedelta(hours=hours),
            )
        )
    db.commit()
    return {name: incident.incident_id for name, incident in made.items()}


def similar(context, headers, incident_id=None):
    incident_id = incident_id or context["incident"].incident_id
    return context["client"].get(f"/incidents/{incident_id}/similar", headers=headers)


def ids(response):
    assert response.status_code == 200, response.text
    return {item["incident_id"] for item in response.json()}


def test_admin_sees_every_look_alike_but_not_unrelated_or_itself(context, admin_headers, cases):
    found = ids(similar(context, admin_headers))
    assert found == {cases["handled"], cases["hidden"], cases["removed"]}


def test_analyst_sees_only_cases_they_may_open(context, analyst_headers, cases):
    response = similar(context, analyst_headers)
    assert ids(response) == {cases["handled"]}
    match = response.json()[0]
    assert match["last_action"] == "Blocked the sender domain."
    assert match["resolution_hours"] == 6.0
    assert {"finance", "credential", "harvesting"} <= set(match["shared_words"])
    assert 0.25 <= match["similarity"] <= 1


def test_reporter_never_receives_other_reports_or_actions(context, reporter_headers, cases):
    db = context["db"]
    assert ids(similar(context, reporter_headers)) == set()
    db.get(Incident, cases["handled"]).reported_by = context["reporter"].user_id
    db.commit()
    response = similar(context, reporter_headers)
    assert ids(response) == {cases["handled"]}
    assert response.json()[0]["last_action"] is None


def test_similar_route_hides_inaccessible_incidents(context, analyst_headers, cases):
    assert similar(context, analyst_headers, cases["hidden"]).status_code == 404
    assert similar(context, analyst_headers, 999999).status_code == 404


def test_visibility_filter_agrees_with_the_single_incident_rule(context, cases):
    db = context["db"]
    incidents = db.scalars(select(Incident)).all()
    for user in (context["admin"], context["analyst_user"], context["reporter"]):
        expected = {i.incident_id for i in incidents if can_view_incident(db, i, user)}
        found = set(db.scalars(select(Incident.incident_id).where(visible_incidents(user))))
        assert found == expected


def test_ranking_handles_word_forms_and_no_candidates():
    target = "Malware Files encrypted on the server"
    close, far = rank_by_similarity(target, ["Malware encrypting server file", "Printer paper is empty"])
    assert close > 0.25 > far
    assert rank_by_similarity(target, []) == []
