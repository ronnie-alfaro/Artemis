"""Google Workspace credentials and API access for an explicitly linked chat."""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import os
import secrets
import sys
import tempfile
from getpass import getpass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import UUID

import httpx

from app.infrastructure.config_cipher import ConfigurationEncryptionError
from app.infrastructure.openbao_cipher import OpenBaoConfigurationCipher

SCOPES = (
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.calendarlist.readonly",
    "https://www.googleapis.com/auth/drive",
)
REDIRECT = "http://localhost:8765"
OAUTH_ENDPOINT = "https://oauth2.googleapis.com/token"


class GoogleError(Exception):
    pass


class GoogleWorkspace:
    @property
    def directory(self) -> Path:
        return Path(os.getenv("ARTEMIS_MEMORY_DIR", "/data/memory")) / "google-workspace"

    def cipher(self) -> OpenBaoConfigurationCipher:
        return OpenBaoConfigurationCipher(Path("/run/artemis-openbao"), None)

    async def save(self, key: str, data: dict[str, str]) -> None:
        ciphertext = await self.cipher().encrypt(json.dumps(data).encode(), f"google:{key}")
        self.directory.mkdir(mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=self.directory, delete=False) as file:
            target = Path(file.name)
            try:
                file.write(ciphertext)
                file.close()
                target.replace(self.directory / key)
            finally:
                target.unlink(missing_ok=True)

    async def load(self, key: str) -> dict[str, str]:
        try:
            data = (self.directory / key).read_bytes()
        except FileNotFoundError:
            raise GoogleError("Falta vincular Google Workspace para este chat.") from None
        result: dict[str, str] = json.loads(await self.cipher().decrypt(data, f"google:{key}"))
        return result

    async def token(self, credentials: dict[str, str], **fields: str) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
            try:
                response = await client.post(OAUTH_ENDPOINT, data={**credentials, **fields})
                response.raise_for_status()
                data: dict[str, Any] = response.json()
                return data
            except (httpx.HTTPError, ValueError):
                raise GoogleError(
                    "Google rechazó la autorización. Revisa o vuelve a vincular la cuenta."
                ) from None

    async def upload_text(
        self,
        conversation: UUID,
        metadata: dict[str, str],
        text: str,
        file_id: str | None,
    ) -> dict[str, Any]:
        boundary = secrets.token_hex(24)
        multipart = (
            f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n"
            f"{json.dumps(metadata)}\r\n"
            f"--{boundary}\r\nContent-Type: text/plain; charset=UTF-8\r\n\r\n"
            f"{text}\r\n--{boundary}--\r\n"
        ).encode()
        return await self.request(
            conversation,
            "PATCH" if file_id else "POST",
            "/upload/drive/v3/files" + (f"/{file_id}" if file_id else ""),
            params={"uploadType": "multipart", "fields": "id,name,mimeType,webViewLink"},
            content=multipart,
            content_type=f"multipart/related; boundary={boundary}",
        )

    async def request(
        self,
        conversation: UUID,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
        content: bytes | None = None,
        content_type: str | None = None,
        read_text: bool = False,
    ) -> dict[str, Any]:
        grant = await self.load(str(conversation))
        credentials = await self.load("client")
        if grant["client_id"] != credentials["client_id"]:
            raise GoogleError("Vuelve a vincular Google con el nuevo cliente OAuth.")
        token = await self.token(
            credentials, grant_type="refresh_token", refresh_token=grant["refresh_token"]
        )
        async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
            try:
                headers = {"Authorization": f"Bearer {token['access_token']}"}
                if content_type:
                    headers["Content-Type"] = content_type
                if read_text:
                    headers["Range"] = "bytes=0-39999"
                origin = (
                    "https://docs.googleapis.com"
                    if path.startswith("/v1/documents")
                    else "https://www.googleapis.com"
                )
                response = await client.request(
                    method,
                    origin + path,
                    params={
                        key: value for key, value in (params or {}).items() if value is not None
                    },
                    json=body,
                    content=content,
                    headers=headers,
                )
                response.raise_for_status()
                if read_text:
                    return {
                        "text": response.content[:40000].decode("utf-8", errors="replace")[:10000]
                    }
                data: dict[str, Any] = response.json()
                return data
            except httpx.HTTPStatusError as error:
                raise GoogleError(f"Google devolvió HTTP {error.response.status_code}.") from None
            except (httpx.RequestError, ValueError, KeyError):
                raise GoogleError("No pude completar la solicitud a Google.") from None


async def configure(args: argparse.Namespace) -> None:
    google = GoogleWorkspace()
    if args.action == "import-client":
        data = json.load(sys.stdin)["web"]
        credentials = {key: data[key] for key in ("client_id", "client_secret")}
        if not all(isinstance(value, str) and value for value in credentials.values()):
            raise ValueError("Credenciales inválidas.")
        await google.save("client", credentials)
        if await google.load("client") != credentials:
            raise GoogleError("Falló la comprobación de credenciales.")
        print("Cliente OAuth cifrado y verificado con OpenBao Transit.")
        return
    if args.conversation is None:
        raise GoogleError("Indica el UUID de la conversación de WhatsApp.")
    if args.action == "unlink":
        (google.directory / str(args.conversation)).unlink(missing_ok=True)
        print("Autorización local eliminada.")
        return
    credentials = await google.load("client")
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    )
    query = urlencode(
        {
            "client_id": credentials["client_id"],
            "redirect_uri": REDIRECT,
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    print("Abre esta URL en tu navegador:\nhttps://accounts.google.com/o/oauth2/v2/auth?" + query)
    returned = urlsplit(getpass("Pega aquí la URL final que muestra el navegador: "))
    expected = urlsplit(REDIRECT)
    values = parse_qs(returned.query)
    if (
        (returned.scheme, returned.netloc, returned.path.rstrip("/"))
        != (expected.scheme, expected.netloc, expected.path)
        or not secrets.compare_digest(values.get("state", [""])[0], state)
        or not values.get("code")
    ):
        raise GoogleError("Google no devolvió una autorización válida.")
    grant = await google.token(
        credentials,
        grant_type="authorization_code",
        code=values["code"][0],
        redirect_uri=REDIRECT,
        code_verifier=verifier,
    )
    if not grant.get("refresh_token") or not set(SCOPES).issubset(grant.get("scope", "").split()):
        raise GoogleError("Google no concedió todos los permisos o falta la autorización offline.")
    await google.save(
        str(args.conversation),
        {
            "client_id": credentials["client_id"],
            "refresh_token": grant["refresh_token"],
        },
    )
    print("Google Workspace vinculado a esta conversación.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("import-client", "link", "unlink"))
    parser.add_argument("conversation", nargs="?", type=UUID)
    try:
        asyncio.run(configure(parser.parse_args()))
    except (GoogleError, ConfigurationEncryptionError) as error:
        sys.exit(str(error))
    except (ValueError, KeyError, TypeError, OSError):
        sys.exit("No se pudo configurar Google Workspace.")
