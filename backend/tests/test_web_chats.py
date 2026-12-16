import os
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from app.api import speech
from app.application.rust_bridge import RustBridge
from app.infrastructure.conversation_bridge import BridgeStore


@pytest.mark.asyncio
async def test_chat_history_is_scoped_ordered_and_paginated():
    dsn = os.getenv("ARTEMIS_BRIDGE_TEST_DSN")
    if not dsn:
        pytest.skip("requires test PostgreSQL")
    store = BridgeStore(dsn)
    await store.start()
    app = FastAPI()
    bridge = RustBridge(store, "http://localhost", {}, AsyncMock(), lambda *_: [])
    app.state.conversation_bridge = bridge
    app.include_router(speech.router)
    owner, other = str(uuid4()), str(uuid4())
    conversation = uuid4()

    @app.middleware("http")
    async def identity(request, call_next):
        request.state.user = {"id": request.headers["x-account"]}
        return await call_next(request)

    try:
        await store.pool.executemany("""
            INSERT INTO bridge_turns (id, channel, bot, conversation, payload, phase, reply)
            VALUES ($1, $2, $3, $4, jsonb_build_object('text', $5::text), 'done', $6)
        """, [
            (uuid4(), "web", owner, conversation, str(i), f"reply {i}") for i in range(51)
        ] + [
            (uuid4(), "web", other, conversation, "private", "private"),
            (uuid4(), "whatsapp", owner, conversation, "private", "private"),
        ])
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test",
            headers={"x-account": owner},
        ) as client:
            path = "/api/v1/speech/chats"
            [chat] = (await client.get(path)).json()
            assert chat["title"] == "0" and chat["preview"] == "reply 50"
            page = (await client.get(f"{path}/{conversation}")).json()
            assert page["more"]
            assert [item["text"] for item in page["items"]] == [str(i) for i in range(1, 51)]
            before = page["items"][0]["ordinal"]
            older = (await client.get(f"{path}/{conversation}?before={before}")).json()
            assert not older["more"] and older["items"][0]["text"] == "0"
            empty = await client.get(f"{path}/{conversation}", headers={"x-account": str(uuid4())})
            assert empty.json() == {"items": [], "more": False}
    finally:
        await store.pool.execute("DELETE FROM bridge_turns WHERE conversation=$1", conversation)
        await bridge.client.aclose()
        await store.pool.close()
