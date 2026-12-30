from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe

import jwt

from app.config import get_settings


def test_logout_revokes_all_user_sessions_but_not_other_users(client):
    api, _ = client
    password = token_urlsafe(24)

    def login(email):
        response = api.post("/api/v1/auth/login", json={"email": email, "password": password})
        return response.json()["access_token"]

    def headers(value):
        return {"Authorization": f"Bearer {value}"}

    for email in ("one@example.com", "two@example.com"):
        assert (
            api.post(
                "/api/v1/auth/register",
                json={"organization": email, "email": email, "password": password},
            ).status_code
            == 201
        )
    first = login("one@example.com")
    second = login("one@example.com")
    other = login("two@example.com")
    assert api.post("/api/v1/auth/logout", headers=headers(first)).status_code == 204
    assert api.get("/api/v1/tickets", headers=headers(first)).status_code == 401
    assert api.get("/api/v1/tickets", headers=headers(second)).status_code == 401
    assert api.get("/api/v1/tickets", headers=headers(other)).status_code == 200
    assert api.post("/api/v1/auth/logout", headers=headers(first)).status_code == 401
    assert api.get("/api/v1/tickets", headers=headers(login("one@example.com"))).status_code == 200


def test_old_or_malformed_version_claim_is_rejected(client):
    api, _ = client
    payload = {"organization": "test", "email": "test@example.com", "password": token_urlsafe(24)}
    user = api.post("/api/v1/auth/register", json=payload).json()
    now = datetime.now(UTC)
    claims = {"sub": user["id"], "iat": now, "exp": now + timedelta(minutes=5)}
    secret = get_settings().jwt_secret.get_secret_value()
    for version in (None, True, "0", -1):
        data = claims.copy()
        if version is not None:
            data["ver"] = version
        token = jwt.encode(data, secret, algorithm="HS256")
        assert (
            api.get("/api/v1/tickets", headers={"Authorization": f"Bearer {token}"}).status_code
            == 401
        )
