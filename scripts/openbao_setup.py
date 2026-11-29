#!/usr/bin/env python3
"""Prepare, initialize, and unseal the private Artemis OpenBao service."""
from __future__ import annotations

import argparse
import base64
import fcntl
import http.client
import json
import os
import socket
import ssl
import subprocess
import tempfile
import time
from pathlib import Path

DEFAULT_STATE = Path("/var/lib/artemis-openbao")
ROOT = Path(__file__).resolve().parents[1]
POLICY = """
path "transit/encrypt/artemis-config" { capabilities = ["update"] }
path "transit/decrypt/artemis-config" { capabilities = ["update"] }
"""


def write_secret(path: Path, value: str, *, owner: int = 0) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(value + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        os.fchown(handle.fileno(), owner, 0)
        os.fchmod(handle.fileno(), 0o400)
    temporary.replace(path)
    descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def prepare(state: Path) -> None:
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    state.chmod(0o700)
    tls = state / "tls"
    client = state / "client"
    recovery = state / "recovery"
    for path in (tls, client, recovery):
        path.mkdir(exist_ok=True)
        path.chmod(0o700 if path == recovery else 0o755)
    with (state / ".setup.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        server_cert, server_key = tls / "server.crt", tls / "server.key"
        if not server_cert.exists() and not server_key.exists():
            with tempfile.TemporaryDirectory(dir=state) as directory:
                temporary = Path(directory)
                subprocess.run([
                    "openssl", "req", "-x509", "-newkey", "rsa:3072", "-noenc",
                    "-days", "825", "-subj", "/CN=openbao", "-addext",
                    "subjectAltName=DNS:openbao", "-keyout", str(temporary / "server.key"),
                    "-out", str(temporary / "server.crt"),
                ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
                write_secret(server_key, (temporary / "server.key").read_text().strip(), owner=100)
                write_secret(server_cert, (temporary / "server.crt").read_text().strip(), owner=100)
        if not server_cert.is_file() or not server_key.is_file():
            raise RuntimeError("El certificado o la clave TLS están incompletos.")
        write_secret(client / "ca.crt", server_cert.read_text().strip(), owner=10001)
    print("TLS privado preparado.")


class OpenBao:
    def __init__(self, state: Path) -> None:
        container = subprocess.check_output(
            ["docker", "compose", "ps", "-q", "openbao"], cwd=ROOT, text=True,
        ).strip()
        if not container:
            raise RuntimeError("Arranca el servicio openbao antes de continuar.")
        inspection = json.loads(subprocess.check_output(
            ["docker", "inspect", container], cwd=ROOT,
        ))[0]
        networks = inspection["NetworkSettings"]["Networks"]
        self.address = next(network["IPAddress"] for network in networks.values())
        self.tls = ssl.create_default_context(cafile=str(state / "client" / "ca.crt"))

    def request(self, path: str, payload: dict | None = None, token: str | None = None) -> dict:
        connection = http.client.HTTPSConnection("openbao", 8200, context=self.tls, timeout=8)
        # Connect from the Docker host to the private bridge, validating the TLS name.
        connection._create_connection = lambda _endpoint, timeout, source: (
            socket.create_connection((self.address, 8200), timeout, source)
        )
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-Vault-Token"] = token
        try:
            connection.request(
                "POST" if payload is not None else "GET", "/v1/" + path,
                json.dumps(payload) if payload is not None else None, headers,
            )
            response = connection.getresponse()
            if response.status >= 300:
                raise RuntimeError(f"OpenBao rechazó {path} (HTTP {response.status}).")
            body = response.read()
            return json.loads(body) if body else {}
        finally:
            connection.close()

    def wait_for(self, path: str) -> dict:
        deadline = time.monotonic() + 20
        while True:
            try:
                return self.request(path)
            except (OSError, RuntimeError):
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.5)

    def unseal(self, state: Path) -> None:
        health = self.wait_for("sys/seal-status")
        if not health["initialized"]:
            raise RuntimeError("OpenBao todavía no está inicializado.")
        if health["sealed"]:
            share = (state / "recovery" / "unseal-key").read_text().strip()
            if self.request("sys/unseal", {"key": share})["sealed"]:
                raise RuntimeError("OpenBao permanece sellado.")
        self.wait_for("sys/health")
        print("OpenBao inicializado y abierto.")


def verify(bao: OpenBao, state: Path) -> None:
    client = state / "client"
    login = bao.request("auth/approle/login", {
        "role_id": (client / "role-id").read_text().strip(),
        "secret_id": (client / "secret-id").read_text().strip(),
    })
    token = login["auth"]["client_token"]
    context = base64.b64encode(b"artemis-bootstrap-check").decode()
    payload = base64.b64encode(os.urandom(24)).decode()
    cipher = bao.request("transit/encrypt/artemis-config", {
        "plaintext": payload, "context": context,
    }, token)
    restored = bao.request("transit/decrypt/artemis-config", {
        "ciphertext": cipher["data"]["ciphertext"], "context": context,
    }, token)
    if restored["data"]["plaintext"] != payload:
        raise RuntimeError("La prueba de Transit no recuperó el valor esperado.")
    print("Transit verificado con credenciales de aplicación.")


def bootstrap(bao: OpenBao, state: Path) -> None:
    root_file = state / "recovery" / "bootstrap-token"
    unseal_file = state / "recovery" / "unseal-key"
    client = state / "client"
    if not bao.wait_for("sys/seal-status")["initialized"]:
        if root_file.exists() or unseal_file.exists():
            raise RuntimeError("Hay material de recuperación previo. Revisa el volumen.")
        result = bao.request("sys/init", {"secret_shares": 1, "secret_threshold": 1})
        write_secret(unseal_file, result["keys_base64"][0])
        write_secret(root_file, result["root_token"])
    bao.unseal(state)
    if not root_file.exists():
        verify(bao, state)
        return
    token = root_file.read_text().strip()
    mounts = bao.request("sys/mounts", token=token)
    if "transit/" not in mounts:
        bao.request("sys/mounts/transit", {"type": "transit"}, token)
    bao.request("transit/keys/artemis-config", {
        "type": "aes256-gcm96", "derived": True, "exportable": False,
    }, token)
    methods = bao.request("sys/auth", token=token)
    if "approle/" not in methods:
        bao.request("sys/auth/approle", {"type": "approle"}, token)
    bao.request("sys/policies/acl/artemis-transit", {"policy": POLICY}, token)
    role = "auth/approle/role/artemis"
    bao.request(role, {
        "token_policies": ["artemis-transit"], "token_no_default_policy": True,
        "token_type": "batch", "token_ttl": "2m", "token_max_ttl": "2m",
        "secret_id_ttl": "0", "secret_id_num_uses": 0,
    }, token)
    role_id = bao.request(role + "/role-id", token=token)["data"]["role_id"]
    secret_id = bao.request(role + "/secret-id", {}, token)["data"]["secret_id"]
    write_secret(client / "role-id", role_id, owner=10001)
    write_secret(client / "secret-id", secret_id, owner=10001)
    verify(bao, state)
    bao.request("auth/token/revoke-self", {}, token)
    root_file.unlink()
    print("Token raíz temporal revocado.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "bootstrap", "unseal", "verify"))
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.action == "prepare":
            prepare(args.state_dir)
            return
        with (args.state_dir / ".setup.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            bao = OpenBao(args.state_dir)
            if args.action == "bootstrap":
                bootstrap(bao, args.state_dir)
            elif args.action == "unseal":
                bao.unseal(args.state_dir)
            else:
                verify(bao, args.state_dir)
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    except (OSError, ValueError, KeyError, StopIteration, subprocess.SubprocessError):
        raise SystemExit("Falló la operación. Revisa el servicio, los permisos y TLS.") from None


if __name__ == "__main__":
    main()
