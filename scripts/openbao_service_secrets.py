#!/usr/bin/env python3
"""Migrate service credentials into protected files without printing values."""
from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import re
import subprocess
import uuid
from urllib.parse import urlsplit
from pathlib import Path

from openbao_setup import DEFAULT_STATE, ROOT, OpenBao, write_secret

TRANSIT_NAMES = (
    "ARTEMIS_ADMIN_TOKEN",
    "ARTEMIS_WEBHOOK_TOKEN",
    "GITHUB_TOKEN",
    "TMDB_API",
    "TMDB_RAT",
    "ARTEMIS_SUBSTACK_SESSION",
    "ARTEMIS_BUFFER_API_KEY",
)
PREFIX = "artemis-bao-v1:"
CONTEXT_NAME = "ARTEMIS_CONTEXT_TOKEN"


def state_directory() -> Path:
    result = subprocess.check_output(["docker", "compose", "config", "--environment"], cwd=ROOT)
    for line in result.decode().splitlines():
        if line.startswith("ARTEMIS_OPENBAO_STATE_DIR="):
            value = line.partition("=")[2]
            if value:
                return Path(value)
    return DEFAULT_STATE


class ServiceSecrets:
    def __init__(self, state: Path) -> None:
        self.state = state
        bao = OpenBao(state)
        credentials = state / "client"
        self.token = bao.request("auth/approle/login", {
            "role_id": (credentials / "role-id").read_text().strip(),
            "secret_id": (credentials / "secret-id").read_text().strip(),
        })["auth"]["client_token"]
        self.bao = bao

    def _transit(self, operation: str, name: str, **fields: str) -> dict[str, str]:
        context = base64.b64encode(f"service:{name}".encode()).decode()
        return self.bao.request(
            f"transit/{operation}/artemis-config", {"context": context, **fields}, self.token,
        )["data"]

    def read(self, name: str) -> str:
        value = (self.state / "service-secrets" / f"{name}.bao").read_text().strip()
        if not value.startswith(PREFIX):
            raise ValueError("Formato de secreto no reconocido.")
        result = self._transit("decrypt", name, ciphertext=value[len(PREFIX):])
        return base64.b64decode(result["plaintext"], validate=True).decode()

    def write(self, name: str, value: str, *, replace: bool = False) -> None:
        directory = self.state / "service-secrets"
        directory.mkdir(mode=0o750, exist_ok=True)
        os.chown(directory, 10001, 10001)
        os.chmod(directory, 0o750)
        path = directory / f"{name}.bao"
        if path.exists() and not replace:
            if self.read(name) != value:
                raise ValueError("Ya existe un secreto diferente; la importación no lo sobrescribe.")
            return
        plaintext = base64.b64encode(value.encode()).decode()
        result = self._transit("encrypt", name, plaintext=plaintext)
        write_secret(path, PREFIX + result["ciphertext"], owner=10001)
        if self.read(name) != value:
            raise ValueError("La verificación de cifrado no coincidió.")

    def write_context(self, value: str) -> None:
        if len(value) < 32 or any(char.isspace() for char in value):
            raise ValueError("El token compartido no cumple el formato del bridge.")
        directory = self.state / "bridge-secrets"
        directory.mkdir(mode=0o750, exist_ok=True)
        os.chown(directory, 10001, 10001)
        os.chmod(directory, 0o750)
        path = directory / "context-token"
        if path.exists() and path.read_text().rstrip("\r\n") != value:
            raise ValueError("Ya existe un token del bridge diferente.")
        if not path.exists():
            write_secret(path, value, owner=10001)


def import_compose(secrets: ServiceSecrets) -> None:
    result = subprocess.check_output(["docker", "compose", "config", "--environment"], cwd=ROOT)
    environment = dict(line.split("=", 1) for line in result.decode().splitlines() if "=" in line)
    for name in TRANSIT_NAMES:
        if value := environment.get(name):
            secrets.write(name, value)
            print(f"{name}: protegido por Transit.")
    if value := environment.get(CONTEXT_NAME):
        secrets.write_context(value)
        print(f"{CONTEXT_NAME}: guardado en archivo de solo lectura.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=("import-compose", "verify", "configure-substack", "configure-buffer", "configure-rtorrent"),
    )
    parser.add_argument("--handle", help="Usuario público de Substack sin @")
    arguments = parser.parse_args()
    try:
        secrets = ServiceSecrets(state_directory())
        if arguments.action == "import-compose":
            import_compose(secrets)
        elif arguments.action == "configure-substack":
            if not arguments.handle or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", arguments.handle):
                parser.error("Indica --handle con el usuario público de Substack.")
            if not os.isatty(0):
                parser.error("Introduce la sesión desde una terminal interactiva.")
            session = getpass.getpass("Valor de la cookie de sesión de Substack: ").strip()
            if not re.fullmatch(r"[a-zA-Z0-9.%:_~+=/\-]{1,4096}", session):
                parser.error("Formato de sesión inesperado.")
            secrets.write(
                "ARTEMIS_SUBSTACK_SESSION", json.dumps([arguments.handle, session]), replace=True,
            )
            print("Sesión cifrada. Reinicia Artemis API para cargarla.")
        elif arguments.action == "configure-rtorrent":
            if not os.isatty(0):
                parser.error("Usa una terminal interactiva.")
            endpoint = getpass.getpass("URL HTTPS del XML-RPC de rTorrent: ").strip()
            url = urlsplit(endpoint)
            if (url.scheme != "https" or not url.hostname or url.username is not None
                    or url.query or url.fragment or not url.port and ":" in url.netloc
                    or not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?/[A-Za-z0-9_./-]*", endpoint)):
                parser.error("Usa HTTPS sin credenciales, parámetros ni fragmentos.")
            user = getpass.getpass("Usuario Basic: ")
            password = getpass.getpass("Contraseña Basic: ")
            if not user or ":" in user or not password or not (user + password).isprintable():
                parser.error("Credenciales inválidas.")
            secrets.write("ARTEMIS_RTORRENT", json.dumps(
                [endpoint, user, password, uuid.uuid4().hex]
            ), replace=True)
            print("Cifrado verificado. Reinicia la API para cargarla.")
        elif arguments.action == "configure-buffer":
            if not os.isatty(0):
                parser.error("Introduce la clave desde una terminal interactiva.")
            key = getpass.getpass("Clave personal de Buffer: ").strip()
            if not re.fullmatch(r"[!-~]{1,4096}", key):
                parser.error("Formato de clave inesperado.")
            secrets.write("ARTEMIS_BUFFER_API_KEY", key, replace=True)
            print("Clave de Buffer cifrada.")
        else:
            for name in (*TRANSIT_NAMES, "ARTEMIS_RTORRENT"):
                if (secrets.state / "service-secrets" / f"{name}.bao").exists():
                    if not secrets.read(name):
                        raise ValueError("El secreto está vacío.")
                    print(f"{name}: verificado.")
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.CalledProcessError):
        raise SystemExit("No se pudieron preparar o verificar los secretos de servicio.") from None


if __name__ == "__main__":
    main()
