"""Password and session storage for the initial Artemis administrator."""
from __future__ import annotations

import asyncio
import getpass
import hashlib
import secrets
import sys
from datetime import timedelta
from typing import Literal
from uuid import uuid4

import asyncpg

from app.infrastructure.database_config import require_database_url

USERNAME = "ronnie"
SESSION_SECONDS = 8 * 60 * 60

SCHEMA = """
CREATE TABLE IF NOT EXISTS artemis_users (
    id uuid PRIMARY KEY,
    username text NOT NULL UNIQUE,
    role text NOT NULL CHECK (role = 'admin'),
    password_salt bytea NOT NULL,
    password_hash bytea NOT NULL,
    failed_attempts integer NOT NULL DEFAULT 0,
    locked_until timestamptz
);
CREATE TABLE IF NOT EXISTS artemis_user_sessions (
    token_hash bytea PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES artemis_users(id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);
"""


DIRECTORY_SCHEMA = """
CREATE TABLE IF NOT EXISTS artemis_pending_users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    username text NOT NULL UNIQUE CHECK (username ~ '^[a-z][a-z0-9_-]{2,31}$'),
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'suspended')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS artemis_user_admin_audit (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor text NOT NULL,
    subject text NOT NULL,
    action text NOT NULL,
    occurred_at timestamptz NOT NULL DEFAULT now()
);
"""

SIGNUP_SCHEMA = """
ALTER TABLE artemis_pending_users ADD COLUMN IF NOT EXISTS display_name text;
ALTER TABLE artemis_pending_users ADD COLUMN IF NOT EXISTS email text;
ALTER TABLE artemis_pending_users ADD COLUMN IF NOT EXISTS country char(2);
CREATE UNIQUE INDEX IF NOT EXISTS artemis_pending_users_email_unique
    ON artemis_pending_users (email);
CREATE TABLE IF NOT EXISTS artemis_signup_invitations (
    code_hash bytea PRIMARY KEY CHECK (octet_length(code_hash) = 32),
    created_at timestamptz NOT NULL DEFAULT now(),
    redeemed_at timestamptz,
    redeemed_by uuid REFERENCES artemis_pending_users(id)
);
"""


def password_hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(
        password.encode(), salt=salt, n=2**17, r=8, p=1,
        maxmem=256 * 1024**2, dklen=32,
    )


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


class OperatorAuth:
    def __init__(self, database_url: str) -> None:
        self.database_url = database_url.replace("postgresql+asyncpg://", "postgresql://", 1)

    async def start(self) -> None:
        self.pool = await asyncpg.create_pool(self.database_url, min_size=1, max_size=4)

    async def close(self) -> None:
        await self.pool.close()

    async def signup(
        self, username: str, display_name: str, email: str, country: str, invitation: str,
    ) -> Literal["pending", "invalid_invitation", "duplicate"]:
        async with self.pool.acquire() as connection, connection.transaction():
            digest = token_hash(invitation)
            valid = await connection.fetchval("""
                SELECT true FROM artemis_signup_invitations
                WHERE code_hash = $1 AND redeemed_at IS NULL FOR UPDATE
            """, digest)
            if not valid:
                return "invalid_invitation"
            user_id = await connection.fetchval("""
                INSERT INTO artemis_pending_users (username, display_name, email, country)
                SELECT $1, $2, $3, $4
                WHERE NOT EXISTS (SELECT 1 FROM artemis_users WHERE username = $1)
                ON CONFLICT DO NOTHING RETURNING id
            """, username, display_name, email, country)
            if user_id is None:
                return "duplicate"
            await connection.execute("""
                UPDATE artemis_signup_invitations SET redeemed_at = now(), redeemed_by = $2
                WHERE code_hash = $1
            """, digest, user_id)
            await connection.execute("""
                INSERT INTO artemis_user_admin_audit (actor, subject, action)
                VALUES ('registro', $1, 'registered')
            """, username)
            return "pending"

    async def provision(self, password: str) -> None:
        salt = secrets.token_bytes(32)
        digest = await asyncio.to_thread(password_hash, password, salt)
        async with self.pool.acquire() as connection, connection.transaction():
            await connection.execute(SCHEMA)
            user_id = await connection.fetchval(
                """INSERT INTO artemis_users (id, username, role, password_salt, password_hash)
                   VALUES ($1, $2, 'admin', $3, $4)
                   ON CONFLICT (username) DO UPDATE SET password_salt = EXCLUDED.password_salt,
                   password_hash = EXCLUDED.password_hash, failed_attempts = 0, locked_until = NULL
                   RETURNING id""",
                uuid4(), USERNAME, salt, digest,
            )
            await connection.execute(
                "DELETE FROM artemis_user_sessions WHERE user_id = $1", user_id,
            )

    async def login(self, username: str, password: str) -> tuple[str | None, bool]:
        """Return a session token and whether the attempt was throttled."""
        async with self.pool.acquire() as connection, connection.transaction():
            # Bound expensive password verification across processes and replicas.
            if not await connection.fetchval("SELECT pg_try_advisory_xact_lock(1949832101)"):
                return None, True
            user = await connection.fetchrow(
                """SELECT *, locked_until > now() AS locked FROM artemis_users
                   WHERE username = $1 FOR UPDATE""", USERNAME,
            )
            if user is None or user["locked"]:
                return None, user is not None
            digest = await asyncio.to_thread(password_hash, password, user["password_salt"])
            if not (secrets.compare_digest(digest, user["password_hash"]) and username == USERNAME):
                await connection.execute(
                    """UPDATE artemis_users SET failed_attempts =
                       CASE WHEN locked_until IS NOT NULL THEN 1 ELSE failed_attempts + 1 END,
                       locked_until = CASE WHEN locked_until IS NULL AND failed_attempts >= 4
                       THEN now() + interval '5 minutes' ELSE NULL END WHERE id = $1""",
                    user["id"],
                )
                return None, False
            await connection.execute(
                "UPDATE artemis_users SET failed_attempts = 0, locked_until = NULL WHERE id = $1",
                user["id"],
            )
            await connection.execute("DELETE FROM artemis_user_sessions WHERE expires_at <= now()")
            token = secrets.token_urlsafe(32)
            await connection.execute(
                "INSERT INTO artemis_user_sessions VALUES ($1, $2, now() + $3::interval)",
                token_hash(token), user["id"], timedelta(seconds=SESSION_SECONDS),
            )
            return token, False

    async def identity(self, token: str) -> dict[str, str] | None:
        if len(token) != 43 or not token.isascii():
            return None
        row = await self.pool.fetchrow(
            """SELECT u.id::text AS id, u.username, u.role FROM artemis_user_sessions s
               JOIN artemis_users u ON u.id = s.user_id
               WHERE s.token_hash = $1 AND s.expires_at > now()""", token_hash(token),
        )
        return dict(row) if row else None

    async def logout(self, token: str) -> None:
        if len(token) == 43 and token.isascii():
            await self.pool.execute(
                "DELETE FROM artemis_user_sessions WHERE token_hash = $1", token_hash(token),
            )


async def provision(password: str) -> None:
    store = OperatorAuth(require_database_url())
    await store.start()
    try:
        await store.provision(password)
    finally:
        await store.close()


if __name__ == "__main__":
    if not sys.stdin.isatty():
        raise SystemExit("Se requiere una terminal interactiva.")
    password = getpass.getpass("Nueva contraseña de ronnie: ")
    if not 20 <= len(password) <= 256 or not password.strip():
        raise SystemExit("Usa una contraseña de entre 20 y 256 caracteres.")
    if password != getpass.getpass("Repite la contraseña: "):
        raise SystemExit("Las contraseñas no coinciden.")
    asyncio.run(provision(password))
    print("Cuenta ronnie preparada. Se revocaron las sesiones anteriores.")
