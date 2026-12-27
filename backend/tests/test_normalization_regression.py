import os

import pytest
from sqlalchemy import create_engine, text


PG_URL = os.getenv("TEST_POSTGRES_URL")


def test_normalized_lookup_and_multi_skill_endpoints(context, admin_headers):
    client = context["client"]

    # 1. Authoritative departments & asset types
    dept_res = client.post(
        "/departments",
        headers=admin_headers,
        json={"name": "Cloud Security", "description": "Cloud defense team"},
    )
    assert dept_res.status_code == 201, dept_res.text
    assert any(d["department_name"] == "Cloud Security" for d in client.get("/departments", headers=admin_headers).json())

    type_res = client.post(
        "/asset-types",
        headers=admin_headers,
        json={"name": "Kubernetes Cluster", "description": "Container orchestrator"},
    )
    assert type_res.status_code == 201, type_res.text

    # 2. Multiple expertise skills per analyst + duplicate rejection + NULL unverified metrics
    exp1 = client.post("/expertise", headers=admin_headers, json={"name": "Threat Hunting"}).json()
    exp2 = client.post("/expertise", headers=admin_headers, json={"name": "Cloud Forensics"}).json()
    analyst_id = context["analyst"].user_id

    dup_res = client.put(
        f"/analysts/{analyst_id}/expertise",
        headers=admin_headers,
        json={
            "skills": [
                {"expertise_id": exp1["expertise_id"], "proficiency_level": 5, "years_of_experience": 4},
                {"expertise_id": exp1["expertise_id"], "proficiency_level": 3, "years_of_experience": 2},
            ]
        },
    )
    assert dup_res.status_code == 409

    ok_res = client.put(
        f"/analysts/{analyst_id}/expertise",
        headers=admin_headers,
        json={
            "skills": [
                {"expertise_id": exp1["expertise_id"], "proficiency_level": None, "years_of_experience": None},
                {"expertise_id": exp2["expertise_id"], "proficiency_level": 4, "years_of_experience": 3},
            ]
        },
    )
    assert ok_res.status_code == 200, ok_res.text
    skills = ok_res.json()
    assert len(skills) == 2
    assert skills[0]["proficiency_level"] is None or skills[1]["proficiency_level"] is None

    # 3. Multiple network addresses per asset & historical IP preservation
    asset_id = context["asset"].asset_id
    add_ip = client.post(
        f"/assets/{asset_id}/network-addresses",
        headers=admin_headers,
        json={"ip_address": "10.1.1.26", "interface_name": "eth1", "is_primary": False},
    )
    assert add_ip.status_code == 201, add_ip.text
    addrs = client.get(f"/assets/{asset_id}/network-addresses", headers=admin_headers).json()
    assert len(addrs) == 2

    retire_res = client.patch(
        f"/assets/{asset_id}/network-addresses/{add_ip.json()['address_id']}/retire",
        headers=admin_headers,
    )
    assert retire_res.status_code == 200
    assert retire_res.json()["assigned_until"] is not None

    # 4. Normalization Lab & Schema ER relationships
    lab = client.get("/db-lab/normalization", headers=admin_headers)
    assert lab.status_code == 200, lab.text
    body = lab.json()
    assert body["overview"]["total_tables"] == 22
    assert body["overview"]["bcnf_tables"] == 20
    assert body["overview"]["three_nf_or_higher_tables"] == 20
    assert body["overview"]["below_three_nf_tables"] == ["incidents", "audit_checkpoints"]
    assert len(body["tables"]) == 22
    assert body["live_lossless_check"]["incidents_lossless"] is True
    assert body["live_lossless_check"]["assets_lossless"] is True

    schema = client.get("/db-lab/schema", headers=admin_headers).json()
    assert len(schema["relationships"]) >= 15


@pytest.mark.skipif(not PG_URL, reason="TEST_POSTGRES_URL not set")
def test_postgresql_legacy_columns_removed_and_lossless_joins_hold():
    engine = create_engine(PG_URL, future=True)
    with engine.connect() as conn:
        legacy_cols = conn.execute(
            text(
                """
                SELECT table_name || '.' || column_name
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND (
                    (table_name = 'users' AND column_name = 'department')
                    OR (table_name = 'assets' AND column_name IN ('type', 'department', 'ip_address'))
                    OR (table_name = 'analysts' AND column_name IN ('expertise', 'workload'))
                    OR (table_name = 'incident_assignment' AND column_name = 'role')
                    OR (table_name = 'severity' AND column_name IN ('response_sla_hours', 'resolution_sla_hours'))
                  )
                """
            )
        ).scalars().all()
        assert legacy_cols == []

        # Reconstructed joins match base table row counts (lossless join verification)
        assert conn.execute(text("SELECT COUNT(*) FROM incidents")).scalar_one() == conn.execute(
            text(
                "SELECT COUNT(*) FROM incidents i "
                "JOIN incident_types it ON it.type_id = i.type_id "
                "JOIN severity s ON s.severity_id = i.severity_id "
                "JOIN sla_policies sp ON sp.policy_id = i.sla_policy_id"
            )
        ).scalar_one()
        assert conn.execute(text("SELECT COUNT(*) FROM assets")).scalar_one() == conn.execute(
            text(
                "SELECT COUNT(*) FROM assets a "
                "JOIN asset_types aty ON aty.asset_type_id = a.asset_type_id "
                "JOIN departments d ON d.department_id = a.department_id"
            )
        ).scalar_one()
