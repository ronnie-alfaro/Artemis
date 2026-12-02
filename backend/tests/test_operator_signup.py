from unittest.mock import AsyncMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.operator_auth import SIGNUP, SIGNUP_COUNTRY, install_operator_auth


def test_signup_checks_origin_and_requires_a_valid_invitation():
    app = FastAPI()
    store = AsyncMock()
    app.state.operator_auth = store
    app.state.operator_origin = "https://artemis.example"
    install_operator_auth(app)
    client = TestClient(app)
    profile = {
        "username": "hermes", "display_name": " Hermes ", "email": "Hermes@Example.com",
        "country": "CR", "invitation": "TEST-INVITATION",
    }
    origin = {"Origin": app.state.operator_origin}

    assert client.post(SIGNUP, json=profile).status_code == 403
    invalid = client.post(SIGNUP, json={**profile, "invitation": ""}, headers=origin)
    assert invalid.status_code == 422
    store.signup.assert_not_called()

    for result, status in [("invalid_invitation", 403), ("duplicate", 409), ("pending", 201)]:
        store.signup.return_value = result
        response = client.post(SIGNUP, json=profile, headers=origin)
        assert response.status_code == status
        assert "set-cookie" not in response.headers
    assert response.json() == {"status": "pending"}
    store.signup.assert_awaited_with(
        "hermes", "Hermes", "hermes@example.com", "CR", "TEST-INVITATION",
    )


def test_signup_country_returns_only_a_country_hint():
    app = FastAPI()
    app.state.operator_auth = object()
    install_operator_auth(app)
    client = TestClient(app)
    assert client.get(SIGNUP_COUNTRY, headers={"CF-IPCountry": "CR"}).json() == {"country": "CR"}
    assert client.get(SIGNUP_COUNTRY, headers={"CF-IPCountry": "XX"}).json() == {"country": None}
