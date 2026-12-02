from urllib.parse import unquote, urlsplit

import pytest

from app.infrastructure.database_config import configured_database_url


def test_database_password_file_overrides_url_and_preserves_reserved_characters(
    monkeypatch, tmp_path,
):
    password = "pa:ss@word/%?# +"
    path = tmp_path / "password"
    path.write_text(password + "\n")
    monkeypatch.setenv("POSTGRES_PASSWORD_FILE", str(path))
    monkeypatch.setenv("DATABASE_URL", "postgresql://legacy")
    monkeypatch.setenv("POSTGRES_USER", "test user")
    monkeypatch.setenv("POSTGRES_DB", "test/db")
    url = urlsplit(configured_database_url())
    assert url.hostname == "postgres"
    assert unquote(url.username) == "test user"
    assert unquote(url.password) == password
    assert unquote(url.path) == "/test/db"


def test_missing_password_file_fails_closed(monkeypatch, tmp_path):
    monkeypatch.setenv("POSTGRES_PASSWORD_FILE", str(tmp_path / "missing"))
    monkeypatch.setenv("DATABASE_URL", "postgresql://legacy")
    with pytest.raises(RuntimeError, match="No se pudo leer"):
        configured_database_url()


def test_standalone_database_url(monkeypatch):
    monkeypatch.delenv("POSTGRES_PASSWORD_FILE", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://standalone")
    assert configured_database_url() == "postgresql://standalone"
