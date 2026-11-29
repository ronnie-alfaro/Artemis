from __future__ import annotations

import json
from typing import Self
from uuid import UUID

import asyncpg

from app.domain.channels import ChannelConnection, Provider
from app.infrastructure.config_cipher import ConfigurationCipher, ConfigurationEncryptionError
from app.infrastructure.operator_auth import USERNAME

LEGACY_SCHEMA = """
CREATE TABLE IF NOT EXISTS channel_configuration (
    provider TEXT PRIMARY KEY,
    encrypted_settings BYTEA NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""

ACCOUNT_SCHEMA = """
CREATE TABLE IF NOT EXISTS artemis_account_channels (
    owner_id UUID NOT NULL REFERENCES artemis_users(id),
    provider TEXT NOT NULL CHECK (provider IN ('whatsapp', 'telegram')),
    encrypted_settings BYTEA NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (owner_id, provider)
)
"""


def account_channel_purpose(owner_id: UUID, provider: str) -> str:
    return f"account:{owner_id}:channel:{provider}"


def read_channel_configuration(plaintext: bytes, provider: Provider) -> ChannelConnection:
    try:
        connection = ChannelConnection.model_validate_json(plaintext)
        connection.validate_for(provider)
        return connection
    except ValueError:
        raise ConfigurationEncryptionError() from None


class PostgresChannelConfigurationStore:
    def __init__(
        self, database_url: str, cipher: ConfigurationCipher, *, owner_id: UUID | None = None,
    ) -> None:
        self._database_url = database_url.replace("postgresql+asyncpg://", "postgresql://", 1)
        self._cipher = cipher
        self._owner_id = owner_id
        self._pool: asyncpg.Pool | None = None

    @classmethod
    async def for_installation(cls, database_url: str, cipher: ConfigurationCipher) -> Self:
        """Bind installation channels to the initial admin when it exists."""
        store = cls(database_url, cipher)
        await store.start()
        try:
            pool = store._started_pool()
            if await pool.fetchval("SELECT to_regclass('artemis_users')"):
                store._owner_id = await pool.fetchval(
                    "SELECT id FROM artemis_users WHERE username=$1 AND role='admin'", USERNAME,
                )
            if store._owner_id is not None:
                await pool.execute(ACCOUNT_SCHEMA)
                await store.adopt_legacy()
            return store
        except BaseException:
            await store.aclose()
            raise

    async def start(self) -> None:
        self._pool = await asyncpg.create_pool(self._database_url, min_size=1, max_size=2)
        try:
            await self._pool.execute(LEGACY_SCHEMA)
            if self._owner_id is not None:
                await self._pool.execute(ACCOUNT_SCHEMA)
        except BaseException:
            await self.aclose()
            raise

    def _started_pool(self) -> asyncpg.Pool:
        if self._pool is None:
            raise RuntimeError("Channel configuration store is not started")
        return self._pool

    async def adopt_legacy(self) -> None:
        """Move the installation's legacy credentials into its initial admin account."""
        owner_id = self._owner_id
        if owner_id is None:
            raise RuntimeError("Se requiere el propietario de la instalación.")
        async with self._started_pool().acquire() as connection, connection.transaction():
            await connection.execute("SELECT pg_advisory_xact_lock(1949832102)")
            if not await connection.fetchval(
                "SELECT EXISTS (SELECT 1 FROM artemis_users "
                "WHERE id=$1 AND username=$2 AND role='admin')", owner_id, USERNAME,
            ):
                raise RuntimeError("Solo el propietario inicial puede adoptar canales.")
            rows = await connection.fetch(
                "SELECT provider, encrypted_settings, updated_at "
                "FROM channel_configuration ORDER BY provider FOR UPDATE"
            )
            for row in rows:
                provider = row["provider"]
                if provider not in ("telegram", "whatsapp"):
                    raise RuntimeError("El proveedor del canal anterior no está soportado.")
                plaintext = await self._cipher.decrypt(
                    bytes(row["encrypted_settings"]), f"channel:{provider}",
                )
                read_channel_configuration(plaintext, provider)
                purpose = account_channel_purpose(owner_id, provider)
                encrypted = await self._cipher.encrypt(plaintext, purpose)
                if await self._cipher.decrypt(encrypted, purpose) != plaintext:
                    raise RuntimeError("No se pudo verificar la migración del canal.")
                status = await connection.execute(
                    "INSERT INTO artemis_account_channels "
                    "(owner_id, provider, encrypted_settings, updated_at) VALUES ($1,$2,$3,$4) "
                    "ON CONFLICT (owner_id, provider) DO NOTHING",
                    owner_id, provider, encrypted, row["updated_at"],
                )
                if status != "INSERT 0 1":
                    raise RuntimeError("El canal tiene configuraciones en ambos ámbitos.")
                await connection.execute(
                    "DELETE FROM channel_configuration WHERE provider=$1", provider,
                )

    async def load(self, provider: Provider) -> ChannelConnection | None:
        pool = self._started_pool()
        owner_id = self._owner_id
        if owner_id is None:
            purpose = f"channel:{provider}"
            value = await pool.fetchval(
                "SELECT encrypted_settings FROM channel_configuration WHERE provider=$1", provider,
            )
        else:
            purpose = account_channel_purpose(owner_id, provider)
            value = await pool.fetchval(
                "SELECT encrypted_settings FROM artemis_account_channels "
                "WHERE owner_id=$1 AND provider=$2", owner_id, provider,
            )
        if value is None:
            return None
        return read_channel_configuration(
            await self._cipher.decrypt(bytes(value), purpose), provider,
        )

    async def save(self, provider: Provider, connection: ChannelConnection) -> None:
        pool = self._started_pool()
        owner_id = self._owner_id
        payload = connection.model_dump(mode="json")
        payload["token"] = connection.token.get_secret_value()
        payload_bytes = json.dumps(payload).encode()
        if owner_id is None:
            encrypted = await self._cipher.encrypt(payload_bytes, f"channel:{provider}")
            await pool.execute(
                "INSERT INTO channel_configuration(provider, encrypted_settings) VALUES ($1,$2) "
                "ON CONFLICT(provider) DO UPDATE SET "
                "encrypted_settings=EXCLUDED.encrypted_settings, updated_at=now()",
                provider, encrypted,
            )
        else:
            encrypted = await self._cipher.encrypt(
                payload_bytes, account_channel_purpose(owner_id, provider),
            )
            await pool.execute(
                "INSERT INTO artemis_account_channels(owner_id, provider, encrypted_settings) "
                "VALUES ($1,$2,$3) ON CONFLICT(owner_id, provider) DO UPDATE SET "
                "encrypted_settings=EXCLUDED.encrypted_settings, updated_at=now()",
                owner_id, provider, encrypted,
            )

    async def delete(self, provider: Provider) -> None:
        pool = self._started_pool()
        if self._owner_id is None:
            await pool.execute("DELETE FROM channel_configuration WHERE provider=$1", provider)
        else:
            await pool.execute(
                "DELETE FROM artemis_account_channels WHERE owner_id=$1 AND provider=$2",
                self._owner_id, provider,
            )

    async def aclose(self) -> None:
        if self._pool:
            await self._pool.close()
            self._pool = None
