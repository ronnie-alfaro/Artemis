import os
from contextlib import asynccontextmanager
from uuid import uuid4

import asyncpg
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr

from app.domain.channels import ChannelConnection
from app.infrastructure.channel_config import (
    PostgresChannelConfigurationStore,
    account_channel_purpose,
)
from app.infrastructure.config_cipher import ConfigurationEncryptionError, LocalConfigurationCipher
from app.infrastructure.operator_auth import SCHEMA, USERNAME

DATABASE = os.getenv("ARTEMIS_TEST_ACCOUNT_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DATABASE, reason="requires a disposable test PostgreSQL")


@asynccontextmanager
async def database_schema():
    assert DATABASE
    database = DATABASE.replace("postgresql+asyncpg://", "postgresql://", 1)
    connection = await asyncpg.connect(database)
    schema = f"account_channels_test_{uuid4().hex}"
    try:
        await connection.execute(f"CREATE SCHEMA {schema}")
        await connection.execute(f"SET search_path TO {schema}")
        await connection.execute(SCHEMA)
        operator, other = uuid4(), uuid4()
        for account_id, username in ((operator, USERNAME), (other, "account_fixture")):
            await connection.execute(
                "INSERT INTO artemis_users (id, username, role, password_salt, password_hash) "
                "VALUES($1,$2,'admin',$3,$3)", account_id, username, b"disabled-test-account",
            )
        separator = "&" if "?" in database else "?"
        yield connection, f"{database}{separator}search_path={schema}", operator, other
    finally:
        await connection.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        await connection.close()


@pytest.mark.asyncio
async def test_account_credentials_are_isolated_and_legacy_is_moved_once():
    async with database_schema() as (db, dsn, operator, other):
        cipher = LocalConfigurationCipher(Fernet.generate_key().decode())
        legacy = PostgresChannelConfigurationStore(dsn, cipher)
        other_store = PostgresChannelConfigurationStore(dsn, cipher, owner_id=other)
        existing = ChannelConnection(
            token=SecretStr("123:legacy-fixture"), agent_name="123", allowed_user_ids=[42],
            enabled=False,
        )
        different = ChannelConnection(
            token=SecretStr("456:other-fixture"), agent_name="456", allowed_user_ids=[99],
        )
        await legacy.start()
        try:
            await legacy.save("telegram", existing)
            await other_store.start()
            try:
                with pytest.raises(RuntimeError, match="Solo el propietario"):
                    await other_store.adopt_legacy()
                assert await other_store.load("telegram") is None
                await other_store.save("telegram", different)
                operator_store = await PostgresChannelConfigurationStore.for_installation(
                    dsn, cipher,
                )
                try:
                    assert await operator_store.load("telegram") == existing
                    assert await other_store.load("telegram") == different
                    assert await legacy.load("telegram") is None
                    await operator_store.adopt_legacy()
                    encrypted = await db.fetchval(
                        "SELECT encrypted_settings FROM artemis_account_channels "
                        "WHERE owner_id=$1 AND provider='telegram'", operator,
                    )
                    assert b"legacy-fixture" not in encrypted
                    with pytest.raises(ConfigurationEncryptionError):
                        await cipher.decrypt(encrypted, account_channel_purpose(other, "telegram"))
                    with pytest.raises(ConfigurationEncryptionError):
                        await cipher.decrypt(
                            encrypted, account_channel_purpose(operator, "whatsapp"),
                        )
                    await other_store.delete("telegram")
                    assert await other_store.load("telegram") is None
                    assert await operator_store.load("telegram") == existing
                finally:
                    await operator_store.aclose()
            finally:
                await other_store.aclose()
        finally:
            await legacy.aclose()


@pytest.mark.asyncio
async def test_failed_adoption_rolls_back_all_channels():
    async with database_schema() as (db, dsn, operator, _):
        cipher = LocalConfigurationCipher(Fernet.generate_key().decode())
        legacy = PostgresChannelConfigurationStore(dsn, cipher)
        await legacy.start()
        try:
            existing = ChannelConnection(
                token=SecretStr("123:legacy-fixture"), agent_name="123", allowed_user_ids=[42],
            )
            await legacy.save("telegram", existing)
            await db.execute(
                "INSERT INTO channel_configuration(provider, encrypted_settings) "
                "VALUES ('whatsapp', $1)", b"invalid-ciphertext",
            )
            with pytest.raises(ConfigurationEncryptionError):
                await PostgresChannelConfigurationStore.for_installation(dsn, cipher)
            assert await legacy.load("telegram") == existing
            assert await db.fetchval("SELECT count(*) FROM channel_configuration") == 2
            assert await db.fetchval(
                "SELECT count(*) FROM artemis_account_channels WHERE owner_id=$1", operator,
            ) == 0
        finally:
            await legacy.aclose()
