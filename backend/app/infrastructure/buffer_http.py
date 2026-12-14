"""Read the Substack channel associated with an authorized Buffer account."""

import asyncio

import httpx

BUFFER_API_KEY = "ARTEMIS_BUFFER_API_KEY"
BUFFER_URL = "https://api.buffer.com"
ORGANIZATIONS = "query { account { organizations { id } } }"
CHANNELS = """
query Channels($organization: OrganizationId!) {
  channels(input: {organizationId: $organization}) {
    id serviceId service isDisconnected isLocked
  }
}
"""


async def _query(
    client: httpx.AsyncClient, key: str, query: str, variables: dict[str, object] | None = None,
) -> dict[str, object]:
    response = await client.post(
        BUFFER_URL,
        headers={"Authorization": f"Bearer {key}"},
        json={"query": query, "variables": variables or {}},
        follow_redirects=False,
    )
    response.raise_for_status()
    result = response.json()
    data = result.get("data") if isinstance(result, dict) and not result.get("errors") else None
    if not isinstance(data, dict):
        raise ValueError("Buffer no devolvió los datos solicitados.")
    return data


async def _find_channel(
    client: httpx.AsyncClient, key: str, profile_id: str,
) -> tuple[str, str | None]:
    try:
        profile = await _query(client, key, ORGANIZATIONS)
        account = profile["account"]
        if not isinstance(account, dict) or not isinstance(account.get("organizations"), list):
            return "unavailable", None
        channels: dict[str, bool] = {}
        for organization in account["organizations"]:
            if not isinstance(organization, dict) or not isinstance(organization.get("id"), str):
                return "unavailable", None
            result = await _query(client, key, CHANNELS, {"organization": organization["id"]})
            entries = result.get("channels")
            if not isinstance(entries, list):
                return "unavailable", None
            for channel in entries:
                if not isinstance(channel, dict):
                    continue
                service_id, service, channel_id = (
                    channel.get("serviceId"), channel.get("service"), channel.get("id"),
                )
                if (
                    service_id == profile_id
                    and isinstance(service, str) and service.casefold() == "substack"
                    and isinstance(channel_id, str) and channel_id
                ):
                    channels[channel_id] = (
                        channel.get("isDisconnected") is False and channel.get("isLocked") is False
                    )
    except httpx.HTTPStatusError as error:
        if error.response.status_code in {401, 403}:
            return "rejected", None
        return "unavailable", None
    except (httpx.RequestError, ValueError, KeyError):
        return "unavailable", None
    if len(channels) > 1:
        return "ambiguous", None
    if not channels:
        return "channel_not_found", None
    if not next(iter(channels.values())):
        return "channel_unavailable", None
    return "verified", next(iter(channels))


async def verify_buffer_channel(
    client: httpx.AsyncClient, key: str, handle: str, profile_id: str,
) -> dict[str, str]:
    state, _ = await _find_channel(client, key, profile_id)
    return {"state": state, **({"handle": handle} if state == "verified" else {})}


_CREATE_DRAFT = """
mutation Draft($input: CreatePostInput!) {
  createPost(input: $input) {
    ... on PostActionSuccess { post { id status channelId } }
  }
}
"""
_PUBLISH = """
mutation Publish($id: PostId!) {
  publishPostNow(input: {id: $id}) {
    ... on PostActionSuccess { post { id status externalLink } }
  }
}
"""
_POST = """
query Post($id: PostId!) {
  post(input: {id: $id}) { id status externalLink }
}
"""


def _post_result(result: object, operation: str) -> dict[str, object]:
    value = result.get(operation) if isinstance(result, dict) else None
    if operation != "post":
        value = value.get("post") if isinstance(value, dict) else None
    return value if isinstance(value, dict) else {}


async def publish_buffer_note(
    client: httpx.AsyncClient, key: str, profile_id: str, text: str,
) -> tuple[str, str | None]:
    state, channel_id = await _find_channel(client, key, profile_id)
    if not channel_id:
        return state, None
    draft = _post_result(await _query(client, key, _CREATE_DRAFT, {"input": {
        "channelId": channel_id, "text": text, "schedulingType": "automatic",
        "mode": "addToQueue", "saveToDraft": True, "aiAssisted": True, "assets": [], "tagIds": [],
    }}), "createPost")
    post_id = draft.get("id")
    if not isinstance(post_id, str) or not post_id or draft.get("channelId") != channel_id:
        return "uncertain", None
    if draft.get("status") != "draft":
        return "uncertain", None
    published = _post_result(await _query(client, key, _PUBLISH, {"id": post_id}), "publishPostNow")
    if published.get("id") != post_id:
        return "draft", None
    for _ in range(6):
        status, link = published.get("status"), published.get("externalLink")
        if status == "sent":
            return "sent", link if isinstance(link, str) else None
        if status == "error":
            return "error", None
        await asyncio.sleep(1)
        published = _post_result(await _query(client, key, _POST, {"id": post_id}), "post")
        if published.get("id") != post_id:
            return "uncertain", None
    return "pending", None
