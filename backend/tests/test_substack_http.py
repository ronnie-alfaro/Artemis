import httpx
import pytest

from app.infrastructure.substack_http import PROFILE_URL, verify_substack_session


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "payload", "state"), [
    (200, {"handle": "yosoyartemisa"}, "verified"),
    (200, {"handle": "other"}, "wrong_account"),
    (200, {"email": "private@example.test"}, "invalid"),
    (302, {}, "rejected"),
    (403, {}, "rejected"),
    (429, {}, "rate_limited"),
])
async def test_verify_substack_session(
    status: int, payload: dict[str, str], state: str,
) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert str(request.url) == PROFILE_URL
        assert request.headers["cookie"] == "connect.sid=s%3Atest; substack.sid=s%3Atest"
        return httpx.Response(status, json=payload, headers={"Location": "https://example.test"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        result = await verify_substack_session(client, '["yosoyartemisa","s%3Atest"]')
    assert result == (state, "yosoyartemisa" if state == "verified" else None)
