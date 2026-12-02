from pathlib import Path
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.api.main import create_app
from app.infrastructure import service_secrets


def test_transit_credentials_load_before_api_auth(monkeypatch, tmp_path):
    (tmp_path / "ARTEMIS_ADMIN_TOKEN.bao").write_bytes(b"cipher-admin\n")
    (tmp_path / "GITHUB_TOKEN.bao").write_bytes(b"cipher-github\n")
    context = tmp_path / "context-token"
    context.write_text("shared-test-credential\n")
    monkeypatch.setenv("ARTEMIS_SERVICE_SECRETS_DIR", str(tmp_path))
    monkeypatch.setenv("ARTEMIS_CONTEXT_TOKEN_FILE", str(context))
    monkeypatch.setenv("ARTEMIS_REQUIRE_AUTH", "true")
    monkeypatch.delenv("ARTEMIS_AUTH_ORIGIN", raising=False)
    monkeypatch.delenv("ARTEMIS_ADMIN_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    decrypt = AsyncMock(side_effect=[b"admin-test", b"github-test"])

    class Cipher:
        def __init__(self, directory, legacy):
            assert directory == Path("/run/artemis-openbao")
            assert legacy is None
            self.decrypt = decrypt

    monkeypatch.setattr(service_secrets, "OpenBaoConfigurationCipher", Cipher)
    with TestClient(create_app()) as client:
        response = client.get("/api/v1/skills/github/configuration")
        assert response.status_code == 401
        response = client.get(
            "/api/v1/skills/github/configuration", headers={"Authorization": "Bearer admin-test"}
        )
        assert response.status_code == 200
        assert response.json()["credential_source"] == "OpenBao Transit"
        assert service_secrets.service_secret("ARTEMIS_CONTEXT_TOKEN") == "shared-test-credential"
    assert not service_secrets.service_secret("ARTEMIS_ADMIN_TOKEN")
    assert not service_secrets.service_secret("GITHUB_TOKEN")
