import json

import httpx
import pytest

from app.infrastructure.buffer_http import BUFFER_URL, verify_buffer_channel


@pytest.mark.asyncio
@pytest.mark.parametrize(("name", "disconnected", "expected"), [
    ("@yosoyartemisa", False, {"state": "verified", "handle": "yosoyartemisa"}),
    ("@different", False, {"state": "channel_not_found"}),
    ("@yosoyartemisa", True, {"state": "channel_unavailable"}),
])
async def test_verify_buffer_channel(name, disconnected, expected) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == BUFFER_URL
        assert request.headers["authorization"] == "Bearer test-key"
        payload = json.loads(request.content)
        if "organizations" in payload["query"]:
            data = {"account": {"organizations": [{"id": "example"}]}}
        else:
            assert payload["variables"] == {"organization": "example"}
            data = {"channels": [{
                "id": "channel", "name": name, "service": "substack",
                "isDisconnected": disconnected, "isLocked": False,
            }]}
        return httpx.Response(200, json={"data": data})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        assert await verify_buffer_channel(client, "test-key", "yosoyartemisa") == expected
