"""Use OpenBao Transit without exposing a root token to the Artemis API."""
from __future__ import annotations

import base64
import ssl
from pathlib import Path
from typing import TYPE_CHECKING

import httpx

if TYPE_CHECKING:
    from app.infrastructure.config_cipher import ConfigurationCipher

MOUNT = "/v1/transit"
KEY = "artemis-config"


class OpenBaoConfigurationCipher:
    prefix = b"artemis-bao-v1:"

    def __init__(self, directory: Path, legacy: ConfigurationCipher | None) -> None:
        self._directory = directory
        self._legacy = legacy
        self._tls = ssl.create_default_context(cafile=str(directory / "ca.crt"))

    async def _write(self, operation: str, payload: dict[str, str], result: str) -> str:
        from app.infrastructure.config_cipher import ConfigurationEncryptionError

        try:
            async with httpx.AsyncClient(
                base_url="https://openbao:8200", verify=self._tls, trust_env=False, timeout=5,
            ) as client:
                # Read current credentials so atomic replacement does not require an API restart.
                login = await client.post("/v1/auth/approle/login", json={
                    "role_id": (self._directory / "role-id").read_text().strip(),
                    "secret_id": (self._directory / "secret-id").read_text().strip(),
                })
                login.raise_for_status()
                token = login.json()["auth"]["client_token"]
                response = await client.post(
                    f"{MOUNT}/{operation}/{KEY}", json=payload, headers={"X-Vault-Token": token},
                )
                response.raise_for_status()
                value = response.json()["data"][result]
                if not isinstance(value, str):
                    raise ValueError("Invalid Transit response")
                return value
        except (OSError, httpx.HTTPError, ValueError, KeyError, TypeError):
            raise ConfigurationEncryptionError() from None

    async def encrypt(self, plaintext: bytes, purpose: str) -> bytes:
        value = await self._write("encrypt", {
            "plaintext": base64.b64encode(plaintext).decode(),
            "context": base64.b64encode(purpose.encode()).decode(),
        }, "ciphertext")
        return self.prefix + value.encode()

    async def decrypt(self, ciphertext: bytes, purpose: str) -> bytes:
        from app.infrastructure.config_cipher import ConfigurationEncryptionError

        if not ciphertext.startswith(self.prefix):
            if self._legacy is None:
                raise ConfigurationEncryptionError()
            return await self._legacy.decrypt(ciphertext, purpose)
        try:
            value = await self._write("decrypt", {
                "ciphertext": ciphertext[len(self.prefix):].decode("ascii"),
                "context": base64.b64encode(purpose.encode()).decode(),
            }, "plaintext")
            return base64.b64decode(value, validate=True)
        except ValueError:
            raise ConfigurationEncryptionError() from None
