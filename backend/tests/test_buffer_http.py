import json

import httpx
import pytest

from app.infrastructure.buffer_http import BUFFER_URL, verify_buffer_channel


@pytest.mark.asyncio
@pytest.mark.parametrize(("profile_id", "disconnected", "expected"), [
    ("578443704", False, {"state": "verified", "handle": "yosoyartemisa"}),
    ("999", False, {"state": "channel_not_found"}),
    ("578443704", True, {"state": "channel_unavailable"}),
])
async def test_verify_buffer_channel(profile_id, disconnected, expected) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == BUFFER_URL
        assert request.headers["authorization"] == "Bearer test-key"
        payload = json.loads(request.content)
        if "organizations" in payload["query"]:
            data = {"account": {"organizations": [{"id": "example"}]}}
        else:
            assert payload["variables"] == {"organization": "example"}
            data = {"channels": [{
                "id": "channel", "name": "Artemisa", "serviceId": profile_id, "service": "substack",
                "isDisconnected": disconnected, "isLocked": False,
            }]}
        return httpx.Response(200, json={"data": data})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        result = await verify_buffer_channel(client, "test-key", "yosoyartemisa", "578443704")
    assert result == expected
