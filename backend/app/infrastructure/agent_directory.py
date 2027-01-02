from __future__ import annotations

import json
from typing import Any
from uuid import UUID, uuid4

from app.domain.channels import ChannelConnection, Provider
from app.domain.whatsapp import DEFAULT_PERSONA
from app.infrastructure.channel_config import read_channel_configuration
from app.infrastructure.config_cipher import ConfigurationCipher
from app.infrastructure.whatsapp_state import PostgresWhatsAppStateStore

SCHEMA = """
CREATE TABLE IF NOT EXISTS artemis_agents (
    id UUID PRIMARY KEY,
    owner_id UUID NOT NULL REFERENCES artemis_users(id),
    name TEXT NOT NULL CHECK (char_length(name) BETWEEN 1 AND 80),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(owner_id, id)
);
CREATE TABLE IF NOT EXISTS agent_identity (
    agent_id uuid PRIMARY KEY REFERENCES artemis_agents(id) ON DELETE CASCADE,
    version bigint NOT NULL DEFAULT 1, config jsonb NOT NULL, initial jsonb NOT NULL,
    history jsonb NOT NULL DEFAULT '[]', journal jsonb NOT NULL DEFAULT '[]',
    signals jsonb NOT NULL DEFAULT '{}', pending uuid, last_attempt timestamptz,
    spent integer NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS agent_judgments (
    id uuid PRIMARY KEY, agent_id uuid NOT NULL REFERENCES agent_identity(agent_id)
        ON DELETE CASCADE,
    scope text NOT NULL, topic text NOT NULL, events jsonb NOT NULL,
    status text NOT NULL, reviews jsonb NOT NULL DEFAULT '[]',
    due timestamptz, updated_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS agent_judgments_scope
    ON agent_judgments(agent_id, scope, updated_at DESC);
CREATE INDEX IF NOT EXISTS agent_judgments_due ON agent_judgments(due) WHERE due IS NOT NULL;
CREATE TABLE IF NOT EXISTS agent_autonomy (
    agent_id UUID PRIMARY KEY REFERENCES artemis_agents(id) ON DELETE CASCADE,
    daily integer NOT NULL CHECK (daily BETWEEN 1 AND 24),
    provider text NOT NULL, bot text NOT NULL, conversation uuid NOT NULL,
    due timestamptz NOT NULL DEFAULT now(), cursor_turn bigint NOT NULL DEFAULT 0,
    status text NOT NULL DEFAULT 'Pendiente', previous text NOT NULL DEFAULT ''
);
ALTER TABLE agent_autonomy ADD COLUMN IF NOT EXISTS reviews jsonb NOT NULL DEFAULT '[]';
ALTER TABLE agent_autonomy ADD COLUMN IF NOT EXISTS last_sent timestamptz;
CREATE TABLE IF NOT EXISTS artemis_agent_channels (
    owner_id UUID NOT NULL,
    provider TEXT NOT NULL CHECK (provider IN ('whatsapp', 'telegram')),
    connection_name TEXT NOT NULL,
    agent_id UUID NOT NULL,
    PRIMARY KEY(owner_id, provider, connection_name),
    FOREIGN KEY(owner_id, agent_id) REFERENCES artemis_agents(owner_id, id)
);
CREATE TABLE IF NOT EXISTS artemis_agent_channel_credentials (
    owner_id UUID NOT NULL,
    provider TEXT NOT NULL,
    connection_name TEXT NOT NULL,
    encrypted_settings BYTEA NOT NULL,
    PRIMARY KEY(owner_id, provider, connection_name),
    FOREIGN KEY(owner_id, provider, connection_name)
        REFERENCES artemis_agent_channels(owner_id, provider, connection_name) ON DELETE CASCADE
);
"""


class PostgresAgentDirectory(PostgresWhatsAppStateStore):
    def __init__(self, database_url: str, owner_id: UUID) -> None:
        super().__init__(database_url, owner_id=owner_id)
        self.owner = owner_id

    async def start(self) -> None:
        await super().start()
        await self._connection_pool.execute(SCHEMA)

    @staticmethod
    def key(agent_id: UUID) -> str:
        return f"agent:{agent_id}"

    async def list_agents(self) -> list[dict[str, Any]]:
        rows = await self._connection_pool.fetch("""
            SELECT id, COALESCE(p.display_name, a.name) AS name
            FROM artemis_agents a LEFT JOIN whatsapp_agent_personas p
                ON p.agent_name = 'agent:' || a.id::text AND p.owner_id = a.owner_id
            WHERE a.owner_id=$1 ORDER BY a.created_at, a.id
        """, self.owner)
        return [dict(row) for row in rows]

    async def owns(self, agent_id: UUID) -> bool:
        return bool(await self._connection_pool.fetchval("""
            SELECT EXISTS(SELECT 1 FROM artemis_agents WHERE owner_id=$1 AND id=$2)
        """, self.owner, agent_id))

    async def create(self, name: str) -> UUID:
        identifier = uuid4()
        persona = DEFAULT_PERSONA.replace("Artemis", name, 1)
        async with self._connection_pool.acquire() as connection, connection.transaction():
            await connection.execute(
                "INSERT INTO artemis_agents(id, owner_id, name) VALUES($1,$2,$3)",
                identifier, self.owner, name,
            )
            await connection.execute("""
                INSERT INTO whatsapp_agent_personas(agent_name, owner_id, persona, display_name)
                VALUES($1,$2,$3,$4)
            """, self.key(identifier), self.owner, persona, name)
            await connection.execute("""
                INSERT INTO whatsapp_agent_profiles(agent_name, greeting) VALUES($1,$2)
            """, self.key(identifier), f"Hola, soy {name}.")
        return identifier

    async def delete(self, agent_id: UUID) -> bool:
        key = self.key(agent_id)
        async with self._connection_pool.acquire() as connection, connection.transaction():
            deleted = await connection.fetchval("""
                DELETE FROM artemis_agents WHERE owner_id=$1 AND id=$2 RETURNING id
            """, self.owner, agent_id)
            if deleted is None:
                return False
            await connection.execute("""
                DELETE FROM whatsapp_agent_personas WHERE owner_id=$1 AND agent_name=$2
            """, self.owner, key)
            await connection.execute("DELETE FROM whatsapp_agent_profiles WHERE agent_name=$1", key)
            await connection.execute("DELETE FROM whatsapp_skill_bindings WHERE agent_name=$1", key)
        return True

    async def resolve(self, provider: Provider, connection_name: str) -> UUID:
        pool = self._connection_pool
        statement = """
            SELECT agent_id FROM artemis_agent_channels
            WHERE owner_id=$1 AND provider=$2 AND connection_name=$3
        """
        existing: UUID | None = await pool.fetchval(
            statement, self.owner, provider, connection_name,
        )
        if existing is not None:
            return existing
        # Serializes adoption across live pollers and API requests.
        async with pool.acquire() as connection, connection.transaction():
            await connection.execute("SELECT pg_advisory_xact_lock(1949832105)")
            existing = await connection.fetchval(statement, self.owner, provider, connection_name)
            if existing is not None:
                return existing
            identifier = uuid4()
            legacy = connection_name if provider == "whatsapp" else f"telegram:{connection_name}"
            name = "Artemis" if provider == "whatsapp" else "Artemis · Telegram"
            profile_key = self.key(identifier)
            await connection.execute(
                "INSERT INTO artemis_agents(id, owner_id, name) VALUES($1,$2,$3)",
                identifier, self.owner, name,
            )
            await connection.execute("""
                INSERT INTO whatsapp_agent_personas
                    (agent_name, owner_id, persona, core, portrait, display_name,
                     confirm_memory_changes)
                SELECT $1, owner_id, persona, core, portrait, display_name, confirm_memory_changes
                FROM whatsapp_agent_personas
                WHERE agent_name=$2 AND owner_id=$3
            """, profile_key, legacy, self.owner)
            await connection.execute("""
                INSERT INTO whatsapp_agent_profiles(agent_name, greeting)
                SELECT $1, greeting FROM whatsapp_agent_profiles WHERE agent_name=$2
            """, profile_key, legacy)
            await connection.execute("""
                INSERT INTO whatsapp_skill_bindings(agent_name, capability)
                SELECT $1, capability FROM whatsapp_skill_bindings WHERE agent_name=$2
            """, profile_key, legacy)
            await connection.execute("""
                INSERT INTO artemis_agent_channels(owner_id, provider, connection_name, agent_id)
                VALUES($1,$2,$3,$4)
            """, self.owner, provider, connection_name, identifier)
            return identifier

    async def assign(self, provider: Provider, connection_name: str, agent_id: UUID) -> None:
        await self._connection_pool.execute("""
            INSERT INTO artemis_agent_channels(owner_id, provider, connection_name, agent_id)
            VALUES($1,$2,$3,$4) ON CONFLICT(owner_id, provider, connection_name)
            DO UPDATE SET agent_id=EXCLUDED.agent_id
        """, self.owner, provider, connection_name, agent_id)

    def channel_purpose(self, provider: Provider, name: str) -> str:
        return f"account:{self.owner}:agent-channel:{provider}:{name}"

    async def saved_connections(
        self, cipher: ConfigurationCipher,
    ) -> list[tuple[Provider, ChannelConnection]]:
        rows = await self._connection_pool.fetch("""
            SELECT provider, connection_name, encrypted_settings
            FROM artemis_agent_channel_credentials WHERE owner_id=$1
        """, self.owner)
        result = []
        for row in rows:
            provider, name = row["provider"], row["connection_name"]
            plaintext = await cipher.decrypt(
                bytes(row["encrypted_settings"]), self.channel_purpose(provider, name),
            )
            result.append((provider, read_channel_configuration(plaintext, provider)))
        return result

    async def create_connection(
        self, agent_id: UUID, provider: Provider, settings: ChannelConnection,
        cipher: ConfigurationCipher,
    ) -> None:
        name = settings.agent_name
        payload = settings.model_dump(mode="json")
        payload["token"] = settings.token.get_secret_value()
        encrypted = await cipher.encrypt(
            json.dumps(payload).encode(), self.channel_purpose(provider, name),
        )
        async with self._connection_pool.acquire() as connection, connection.transaction():
            await connection.execute("SELECT pg_advisory_xact_lock(1949832105)")
            await connection.execute("""
                INSERT INTO artemis_agent_channels(owner_id, provider, connection_name, agent_id)
                VALUES($1,$2,$3,$4)
            """, self.owner, provider, name, agent_id)
            await connection.execute("""
                INSERT INTO artemis_agent_channel_credentials
                    (owner_id, provider, connection_name, encrypted_settings)
                VALUES($1,$2,$3,$4)
            """, self.owner, provider, name, encrypted)

    async def remove_created_connection(self, provider: Provider, name: str) -> None:
        await self._connection_pool.execute("""
            DELETE FROM artemis_agent_channels
            WHERE owner_id=$1 AND provider=$2 AND connection_name=$3 AND EXISTS (
                SELECT 1 FROM artemis_agent_channel_credentials
                WHERE owner_id=$1 AND provider=$2 AND connection_name=$3
            )
        """, self.owner, provider, name)
