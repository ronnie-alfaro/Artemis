from io import BytesIO
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image

from app.api.main import create_app
from app.domain.whatsapp import PersonaProfile, WhatsAppChannelStatus


def test_chat_returns_status_response_and_request_id() -> None:
    with TestClient(create_app()) as client:
        response = client.post("/api/v1/chat", json={"content": "hello Artemis"})
    assert response.status_code == 200
    payload = response.json()
    assert "Hola, soy tu asistente" in payload["message"]["content"]
    assert payload["plan"]["nodes"][0]["capability"] == "assistant.status"
    assert payload["executions"][0]["status"] == "completed"
    assert response.headers["x-request-id"]


def test_unknown_capability_is_a_safe_error() -> None:
    with TestClient(create_app()) as client:
        response = client.post(
            "/api/v1/chat", json={"content": "hello", "required_capabilities": ["unknown"]}
        )
    assert response.status_code == 422
    assert response.json()["code"] == "planning_error"


def test_whatsapp_status_is_safe_when_not_configured() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/api/v1/channels/whatsapp")
    assert response.status_code == 200
    assert response.json() == {
        "configured": False,
        "agent_name": None,
        "running": False,
        "last_error": None,
    }


def test_admin_token_protects_control_plane_api(monkeypatch) -> None:
    monkeypatch.setenv("ARTEMIS_ADMIN_TOKEN", "operator-secret")
    with TestClient(create_app()) as client:
        protected = client.get("/api/v1/channels/whatsapp")
        memory = client.get("/api/v1/memory/agent_memory")
        status = client.get("/api/v1/auth/status")
        authorized = client.get(
            "/api/v1/channels/whatsapp", headers={"Authorization": "Bearer operator-secret"}
        )
    assert memory.status_code == 401
    assert protected.status_code == 401
    assert status.json() == {"authentication_required": True}
    assert authorized.status_code == 200


def test_whatsapp_skill_save_accepts_mandatory_status_on_round_trip() -> None:
    class Runtime:
        def __init__(self) -> None:
            self.saved: list[str] = []

        def status(self) -> WhatsAppChannelStatus:
            return WhatsAppChannelStatus(configured=True, agent_name="primary", running=True)

        async def capabilities(self) -> list[str]:
            return ["assistant.status", *self.saved]

        async def set_capabilities(self, capabilities: list[str]) -> None:
            self.saved = capabilities

    runtime = Runtime()
    app = create_app()
    with TestClient(app) as client:
        app.state.whatsapp = runtime
        app.state.karakeep_configured = True
        response = client.put(
            "/api/v1/agents/whatsapp/primary/skills",
            json={"capabilities": ["assistant.status", "karakeep.bookmarks"]},
        )
        loaded = client.get("/api/v1/agents/whatsapp/primary/skills")
    assert response.status_code == 200
    assert loaded.status_code == 200
    assert runtime.saved == ["karakeep.bookmarks"]
    assert loaded.json()["capabilities"] == ["assistant.status", "karakeep.bookmarks"]


def test_whatsapp_editorial_skill_is_visible_and_not_saved(monkeypatch) -> None:
    from app.infrastructure.buffer_http import BUFFER_API_KEY

    monkeypatch.setattr(
        "app.api.main.protected_service_secret",
        lambda name: "set" if name == BUFFER_API_KEY else "",
    )

    class Runtime:
        def __init__(self) -> None:
            self.saved: list[str] = []

        def status(self) -> WhatsAppChannelStatus:
            return WhatsAppChannelStatus(configured=True, agent_name="primary", running=True)

        async def capabilities(self) -> list[str]:
            return ["assistant.status", *self.saved]

        async def set_capabilities(self, capabilities: list[str]) -> None:
            self.saved = capabilities

    runtime = Runtime()
    app = create_app()
    with TestClient(app) as client:
        app.state.whatsapp = runtime
        app.state.telegram = runtime
        app.state.karakeep_configured = True
        response = client.put(
            "/api/v1/agents/whatsapp/primary/skills",
            json={"capabilities": [
                "assistant.status", "substack.editorial", "karakeep.bookmarks",
            ]},
        )
        loaded = client.get("/api/v1/agents/whatsapp/primary/skills")
        telegram = client.get("/api/v1/agents/telegram/primary/skills")
        rejected = client.put(
            "/api/v1/agents/telegram/primary/skills",
            json={"capabilities": ["substack.editorial"]},
        )
    assert response.status_code == 200
    assert runtime.saved == ["karakeep.bookmarks"]
    assert loaded.json()["capabilities"] == [
        "assistant.status", "karakeep.bookmarks", "substack.editorial",
    ]
    assert "substack.editorial" not in telegram.json()["capabilities"]
    assert rejected.status_code == 422


def test_each_bot_has_a_persona_and_old_profile_updates_preserve_it():
    class Runtime:
        def __init__(self):
            self.personality = "Cercano y breve"
            self.display_name = None
            self.confirm_memory_changes = True
            self.picture = None
            self.welcome = "Hola"

        def status(self):
            return WhatsAppChannelStatus(configured=True, agent_name="primary", running=True)

        async def persona_profile(self):
            return PersonaProfile(
                self.personality, display_name=self.display_name,
                confirm_memory_changes=self.confirm_memory_changes,
            )

        async def portrait(self):
            return self.picture

        async def set_portrait(self, value):
            self.picture = value
            return True

        async def greeting(self):
            return self.welcome

        async def set_persona(self, value, display_name, confirm_memory_changes):
            self.personality = value
            if display_name is not None:
                self.display_name = display_name
            if confirm_memory_changes is not None:
                self.confirm_memory_changes = confirm_memory_changes

        async def set_greeting(self, value):
            self.welcome = value

    app = create_app()
    with TestClient(app) as client:
        whatsapp, telegram = Runtime(), Runtime()
        app.state.whatsapp, app.state.telegram = whatsapp, telegram
        response = client.put(
            "/api/v1/persona/telegram/primary",
            json={"persona": "Hablas como pirata", "display_name": "  Capitana  "},
        )
        assert response.status_code == 200
        assert response.json()["persona"] == "Hablas como pirata"
        assert whatsapp.personality == "Cercano y breve"
        assert client.get("/api/v1/persona/telegram").json() == {
            "agent_name": "primary", "persona": "Hablas como pirata", "display_name": "Capitana",
            "confirm_memory_changes": True,
        }
        assert client.put(
            "/api/v1/persona/telegram/other", json={"persona": "Cambio"},
        ).status_code == 404
        client.put("/api/v1/agents/telegram/primary/profile", json={"greeting": "Bienvenido"})
        assert telegram.personality == "Hablas como pirata"
        invalid = client.put(
            "/api/v1/agents/telegram/primary/profile", json={"greeting": "Cambio", "persona": "   "}
        )
        assert invalid.status_code == 422
        assert telegram.welcome == "Bienvenido"
        portrait_path = "/api/v1/persona/telegram/primary/portrait"
        assert client.get(portrait_path).status_code == 404
        assert client.put(portrait_path, content=b"<svg/>").status_code == 422
        assert client.put(portrait_path, content=b"x" * (5 * 1024 * 1024 + 1)).status_code == 413
        image = BytesIO()
        Image.new("RGBA", (900, 300), (0, 0, 0, 0)).save(image, format="PNG")
        uploaded = client.put(portrait_path, content=image.getvalue())
        assert uploaded.status_code == 200
        assert uploaded.headers["content-type"] == "image/webp"
        assert client.get(portrait_path).content == uploaded.content
        assert client.get("/api/v1/persona/whatsapp/primary/portrait").status_code == 404
        with Image.open(BytesIO(uploaded.content)) as saved:
            assert saved.size == (768, 256)
            assert saved.getpixel((0, 0))[3] == 0
        app.state.persona_owner = uuid4()
        assert client.get(portrait_path).status_code == 403
        assert client.put(portrait_path, content=image.getvalue()).status_code == 403
        assert client.get("/api/v1/persona/telegram").status_code == 403
        assert client.put(
            "/api/v1/persona/telegram/primary", json={"persona": "Cambio"},
        ).status_code == 403
        assert telegram.personality == "Hablas como pirata"

        class Auth:
            async def identity(self, token):
                return {"id": token, "username": "admin", "role": "admin"}

        app.state.operator_auth = Auth()
        app.state.operator_origin = "https://artemis.example"
        client.cookies.set("__Host-artemis_session", str(uuid4()))
        assert client.get("/api/v1/persona/telegram").status_code == 403
        client.cookies.set("__Host-artemis_session", str(app.state.persona_owner))
        assert client.get("/api/v1/persona/telegram").status_code == 200
        updated = client.put(
            "/api/v1/persona/telegram/primary",
            json={"persona": "Cambio autorizado", "confirm_memory_changes": False},
            headers={"Origin": app.state.operator_origin},
        )
        assert updated.status_code == 200
        assert telegram.personality == "Cambio autorizado"
        assert updated.json()["display_name"] == "Capitana"
        assert whatsapp.display_name is None
        assert updated.json()["confirm_memory_changes"] is False
        assert whatsapp.confirm_memory_changes is True


def test_required_auth_fails_closed_without_an_authentication_method(monkeypatch) -> None:
    import pytest

    monkeypatch.setenv("ARTEMIS_REQUIRE_AUTH", "true")
    monkeypatch.delenv("ARTEMIS_ADMIN_TOKEN", raising=False)
    monkeypatch.delenv("ARTEMIS_AUTH_ORIGIN", raising=False)
    with (
        pytest.raises(RuntimeError, match="Configura autenticación"),
        TestClient(create_app()),
    ):
        pytest.fail("The API started without credentials")


def test_production_protects_telemetry_and_bounds_route_labels(monkeypatch) -> None:
    monkeypatch.setenv("ARTEMIS_REQUIRE_AUTH", "true")
    monkeypatch.setenv("ARTEMIS_ADMIN_TOKEN", "test-token-only")
    secret_path_segment = "request-label-fixture"
    headers = {"Authorization": "Bearer test-token-only"}
    with TestClient(create_app()) as client:
        denied = client.get("/metrics/")
        nested = client.get("/metrics/nested")
        invalid = client.get(
            "/api/v1/channels/whatsapp", headers={"Authorization": b"Bearer \xff"},
        )
        rejected = client.get(f"/api/v1/approvals/{secret_path_segment}", headers=headers)
        scrape = client.get("/metrics/", headers=headers)
        health = client.get("/api/v1/health", headers={"X-Request-ID": "x" * 65})
        docs = client.get("/docs")
        schema = client.get("/api/v1/openapi.json")

    assert denied.status_code == nested.status_code == invalid.status_code == 401
    assert denied.headers["cache-control"] == rejected.headers["cache-control"] == "no-store"
    assert rejected.status_code == 422
    assert scrape.status_code == 200
    assert 'path="/api/v1/approvals/{approval_id}"' in scrape.text
    assert secret_path_segment not in scrape.text
    assert health.status_code == 200 and len(health.headers["x-request-id"]) == 36
    assert docs.status_code == 404 and schema.status_code == 401
