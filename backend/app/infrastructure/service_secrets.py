"""Load installation credentials protected by OpenBao Transit."""
from __future__ import annotations

import os
from pathlib import Path

from app.infrastructure.openbao_cipher import OpenBaoConfigurationCipher

TRANSIT_NAMES = (
    "ARTEMIS_ADMIN_TOKEN",
    "ARTEMIS_WEBHOOK_TOKEN",
    "GITHUB_TOKEN",
    "TMDB_API",
    "TMDB_RAT",
    "ARTEMIS_SUBSTACK_SESSION",
    "ARTEMIS_BUFFER_API_KEY",
    "ARTEMIS_RTORRENT",
)
_values: dict[str, str] = {}


def service_secret(name: str) -> str:
    return _values.get(name) or os.getenv(name) or ""


def protected_service_secret(name: str) -> str:
    return _values.get(name, "")


def service_secret_source(name: str) -> str:
    return "OpenBao Transit" if name in _values else "environment"


async def load_service_secrets() -> None:
    values: dict[str, str] = {}
    directory = os.getenv("ARTEMIS_SERVICE_SECRETS_DIR")
    cipher = None
    if directory:
        for name in TRANSIT_NAMES:
            path = Path(directory) / f"{name}.bao"
            try:
                encrypted = path.read_bytes()
            except FileNotFoundError:
                continue
            if cipher is None:
                cipher = OpenBaoConfigurationCipher(Path("/run/artemis-openbao"), None)
            values[name] = (await cipher.decrypt(encrypted.strip(), f"service:{name}")).decode()
    token_file = os.getenv("ARTEMIS_CONTEXT_TOKEN_FILE")
    if token_file:
        try:
            values["ARTEMIS_CONTEXT_TOKEN"] = Path(token_file).read_text().rstrip("\r\n")
        except FileNotFoundError:
            pass
    _values.clear()
    _values.update(values)


def clear_service_secrets() -> None:
    _values.clear()
