def test_intelligent_analyst_recommendation_scoring(context, admin_headers):
    client = context["client"]
    incident_id = context["incident"].incident_id
    resp = client.get(f"/assignments/recommend/{incident_id}", headers=admin_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["incident_id"] == incident_id
    assert body["weights"] == {
        "expertise": 0.45,
        "availability": 0.30,
        "performance": 0.15,
        "experience": 0.10,
    }
    assert len(body["candidates"]) == 1
    candidate = body["candidates"][0]
    assert candidate["analyst_id"] == context["analyst"].user_id
    assert 0.0 <= candidate["score"] <= 1.0
    assert set(candidate["factors"].keys()) == {
        "expertise_match",
        "availability",
        "performance",
        "similar_experience",
    }


def test_db_lab_endpoints_require_admin_and_execute_safely(
    context, admin_headers, analyst_headers
):
    client = context["client"]
    assert client.get("/db-lab/overview", headers=analyst_headers).status_code == 403

    overview = client.get("/db-lab/overview", headers=admin_headers)
    assert overview.status_code == 200, overview.text
    assert overview.json()["tables_count"] >= 19

    schema = client.get("/db-lab/schema", headers=admin_headers)
    assert schema.status_code == 200
    assert any(e["table_name"] == "incidents" for e in schema.json()["entities"])

    tx_sim = client.post("/db-lab/simulate/transaction", headers=admin_headers)
    assert tx_sim.status_code == 200
    assert tx_sim.json()["persisted_change"] is False

    isolation = client.post("/db-lab/simulate/isolation", headers=admin_headers)
    assert isolation.status_code == 200
    assert isolation.json()["levels"] == []
    assert (
        client.post("/db-lab/simulate/isolation", headers=analyst_headers).status_code == 403
    )

    integrity_sim = client.post(
        "/db-lab/simulate/integrity",
        headers=admin_headers,
        json={"scenario": "check_sla"},
    )
    assert integrity_sim.status_code == 200
    assert integrity_sim.json()["rejected"] is True
