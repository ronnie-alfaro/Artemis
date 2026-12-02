"""Resolve PostgreSQL settings for the API and its maintenance commands."""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote


def configured_database_url() -> str | None:
    password_file = os.getenv("POSTGRES_PASSWORD_FILE")
    if not password_file:
        return os.getenv("DATABASE_URL") or None
    try:
        password = Path(password_file).read_text().rstrip("\r\n")
    except (OSError, UnicodeError):
        raise RuntimeError("No se pudo leer el archivo de contraseña de PostgreSQL.") from None
    if not password:
        raise RuntimeError("El archivo de contraseña de PostgreSQL está vacío.")
    user = quote(os.getenv("POSTGRES_USER") or "artemis", safe="")
    database = quote(os.getenv("POSTGRES_DB") or "artemis", safe="")
    return f"postgresql+asyncpg://{user}:{quote(password, safe='')}@postgres:5432/{database}"


def require_database_url() -> str:
    url = configured_database_url()
    if not url:
        raise RuntimeError("Configura la conexión a PostgreSQL.")
    return url
