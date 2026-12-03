"""AppSec remediations from Jazz ISG assessment (VULN-001 … VULN-005)."""

from app.intake.catalog import EXAMPLES
from app.sanitize import sanitize_plain_text


def login(client, email="ayesha.khan@jazz.example"):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "JazzDemo-2026"},
    )
    assert response.status_code == 200, response.text
    token = response.json()["accessToken"]
    return token, {"Authorization": f"Bearer {token}"}


def test_sanitize_strips_script_tags():
    cleaned = sanitize_plain_text(
        'ttZsYxFWvcfCsqFohgxp<script>alert(1)</script>AppSec Testing'
    )
    assert "<" not in cleaned
    assert ">" not in cleaned
    assert "script" not in cleaned.lower()
    assert "ttZsYxFWvcfCsqFohgxp" in cleaned
    assert "AppSec Testing" in cleaned


def test_logout_revokes_token_server_side(client):
    token, headers = login(client)
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200

    logged_out = client.post(
        "/api/v1/auth/logout",
        headers={**headers, "Origin": "http://testserver"},
    )
    assert logged_out.status_code == 200
    assert logged_out.json()["ok"] is True

    replay = client.get("/api/v1/auth/me", headers=headers)
    assert replay.status_code == 401


def test_logout_rejects_cross_site_origin(client):
    token, headers = login(client)
    blocked = client.post(
        "/api/v1/auth/logout",
        headers={**headers, "Origin": "https://example.com", "Referer": "https://example.com/"},
    )
    assert blocked.status_code == 403
    still = client.get("/api/v1/auth/me", headers=headers)
    assert still.status_code == 200


def test_intake_description_sanitized_on_create(client):
    _, headers = login(client)
    payload = {
        "description": "ttZsYxFWvcfCsqFohgxp<script>alert(1)</script>AppSec Testing use case"
    }
    opened = client.post("/api/v1/intake/sessions", headers=headers, json=payload)
    assert opened.status_code == 201, opened.text
    description = opened.json()["description"]
    assert "<script>" not in description
    assert "<" not in description
    assert "ttZsYxFWvcfCsqFohgxp" in description


def test_docs_and_openapi_disabled(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_framework_requires_auth(client):
    assert client.get("/aira_risk_framework.json").status_code == 401
    _, headers = login(client)
    ok = client.get("/aira_risk_framework.json", headers=headers)
    assert ok.status_code in (200, 404)
    if ok.status_code == 200:
        assert "AIRA" in ok.text or "document" in ok.text


def test_session_cookie_samesite_strict(client):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "ayesha.khan@jazz.example", "password": "JazzDemo-2026"},
    )
    assert response.status_code == 200
    cookie = response.headers.get("set-cookie", "")
    assert "aira_session=" in cookie
    assert "samesite=strict" in cookie.lower()


def test_example_intake_still_works(client):
    _, headers = login(client)
    opened = client.post(
        "/api/v1/intake/sessions",
        headers=headers,
        json={"description": EXAMPLES[1]},
    )
    assert opened.status_code == 201, opened.text
