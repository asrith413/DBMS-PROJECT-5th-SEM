import pytest


def test_sql_console_requires_admin(context, analyst_headers, reporter_headers):
    client = context["client"]
    payload = {"query": "SELECT incident_id, title FROM incidents"}

    assert client.post("/sql-console/query", headers=analyst_headers, json=payload).status_code == 403
    assert client.post("/sql-console/query", headers=reporter_headers, json=payload).status_code == 403


def test_sql_console_executes_select_and_cte_queries(context, admin_headers):
    client = context["client"]
    resp = client.post(
        "/sql-console/query",
        headers=admin_headers,
        json={
            "query": "SELECT incident_id, title, status FROM incidents ORDER BY incident_id;"
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["columns"] == ["incident_id", "title", "status"]
    assert body["row_count"] == 1
    assert body["truncated"] is False
    assert body["rows"][0][1] == "Baseline phishing report"

    cte_resp = client.post(
        "/sql-console/query",
        headers=admin_headers,
        json={
            "query": "WITH counts AS (SELECT status, COUNT(*) AS total FROM incidents GROUP BY status) SELECT * FROM counts"
        },
    )
    assert cte_resp.status_code == 200, cte_resp.text
    assert cte_resp.json()["columns"] == ["status", "total"]


@pytest.mark.parametrize(
    "forbidden_query",
    [
        "DELETE FROM incidents",
        "UPDATE incidents SET title = 'hacked'",
        "INSERT INTO incident_types (name, description) VALUES ('X', 'Y')",
        "DROP TABLE audit_logs",
        "SELECT 1; DELETE FROM users",
        "SELECT name, password_hash FROM users",
        "SELECT * FROM incidents FOR UPDATE",
    ],
)
def test_sql_console_blocks_unsafe_or_write_queries(context, admin_headers, forbidden_query):
    resp = context["client"].post(
        "/sql-console/query",
        headers=admin_headers,
        json={"query": forbidden_query},
    )
    assert resp.status_code == 400


def test_sql_console_truncates_max_rows(context, admin_headers):
    resp = context["client"].post(
        "/sql-console/query",
        headers=admin_headers,
        json={"query": "SELECT user_id, name, role FROM users ORDER BY user_id", "max_rows": 2},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["row_count"] == 2
    assert body["truncated"] is True
