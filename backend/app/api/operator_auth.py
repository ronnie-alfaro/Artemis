from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import cast
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from app.infrastructure.operator_auth import DIRECTORY_SCHEMA, SESSION_SECONDS, OperatorAuth

COOKIE = "__Host-artemis_session"
STATUS = "/api/v1/auth/status"
LOGIN = "/api/v1/auth/login"
LOGOUT = "/api/v1/auth/logout"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def require_api_auth() -> bool:
    return os.getenv("ARTEMIS_REQUIRE_AUTH") == "true"


@asynccontextmanager
async def operator_auth_lifespan(app: FastAPI) -> AsyncIterator[None]:
    origin = os.getenv("ARTEMIS_AUTH_ORIGIN", "")
    if not origin:
        if require_api_auth() and not os.getenv("ARTEMIS_ADMIN_TOKEN", "").strip():
            raise RuntimeError("Configura autenticación antes de arrancar Artemis.")
        yield
        return
    url = urlsplit(origin)
    if (
        url.scheme != "https" or not url.hostname or url.username is not None
        or origin != f"https://{url.netloc}"
    ):
        raise RuntimeError("ARTEMIS_AUTH_ORIGIN debe ser un origen HTTPS sin ruta.")
    store = OperatorAuth(os.environ["DATABASE_URL"])
    await store.start()
    try:
        if not await store.pool.fetchval(
            "SELECT EXISTS (SELECT 1 FROM artemis_users "
            "WHERE username = 'ronnie' AND role = 'admin')"
        ):
            raise RuntimeError("Prepara primero la cuenta ronnie.")
        await store.pool.execute(DIRECTORY_SCHEMA)
        app.state.operator_origin = origin
        app.state.operator_auth = store
        yield
    finally:
        app.state.operator_auth = None
        await store.close()


def get_store(request: Request) -> OperatorAuth | None:
    return cast(OperatorAuth | None, getattr(request.app.state, "operator_auth", None))


def check_origin(request: Request) -> None:
    if request.headers.get("origin") != request.app.state.operator_origin:
        raise HTTPException(403, "Origen no autorizado.")


async def session_identity(request: Request, store: OperatorAuth) -> dict[str, str] | None:
    identity = await store.identity(request.cookies.get(COOKIE, ""))
    if identity and request.method not in SAFE_METHODS:
        check_origin(request)
    return identity


def require_persona_owner(request: Request) -> None:
    owner = getattr(request.app.state, "persona_owner", None)
    if owner is not None:
        identity = getattr(request.state, "user", None)
        if not identity or identity.get("id") != str(owner):
            raise HTTPException(403, "Se requiere la sesión del propietario del agente.")


def auth_response(content: dict[str, object], status: int = 200) -> JSONResponse:
    return JSONResponse(content, status, headers={"Cache-Control": "no-store"})


async def credentials(request: Request) -> tuple[str, str]:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 4096:
            raise HTTPException(413, "Solicitud demasiado grande.")
        body.extend(chunk)
    try:
        data = json.loads(body)
        username, password = data["username"], data["password"]
        if isinstance(username, str) and isinstance(password, str):
            password.encode()
            if 1 <= len(username) <= 64 and 1 <= len(password) <= 256:
                return username, password
    except (ValueError, TypeError, KeyError, RecursionError):
        pass
    raise HTTPException(400, "Solicitud de inicio de sesión inválida.")


def install_operator_auth(app: FastAPI) -> None:
    @app.get(STATUS)
    async def auth_status(request: Request) -> JSONResponse:
        store = get_store(request)
        if store is None:
            required = bool(os.getenv("ARTEMIS_ADMIN_TOKEN", "").strip())
            return auth_response({"authentication_required": required})
        identity = await session_identity(request, store)
        return auth_response({
            "authentication_required": True,
            "account_login": True,
            "user": {key: identity[key] for key in ("username", "role")} if identity else None,
        })

    @app.post(LOGIN)
    async def login(request: Request) -> JSONResponse:
        store = get_store(request)
        if store is None:
            raise HTTPException(404)
        check_origin(request)
        token, throttled = await store.login(*await credentials(request))
        if throttled:
            return auth_response({"detail": "Inténtalo de nuevo más tarde."}, 429)
        if token is None:
            return auth_response({"detail": "Usuario o contraseña incorrectos."}, 401)
        response = auth_response({"user": {"username": "ronnie", "role": "admin"}})
        response.set_cookie(
            COOKIE, token, max_age=SESSION_SECONDS, secure=True, httponly=True, samesite="strict",
        )
        return response

    @app.post(LOGOUT)
    async def logout(request: Request) -> JSONResponse:
        store = get_store(request)
        if store is None:
            raise HTTPException(404)
        check_origin(request)
        await store.logout(request.cookies.get(COOKIE, ""))
        response = auth_response({"user": None})
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
        return response
