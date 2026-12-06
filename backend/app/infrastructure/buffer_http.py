"""Read the Substack channel associated with an authorized Buffer account."""

import httpx

BUFFER_API_KEY = "ARTEMIS_BUFFER_API_KEY"
BUFFER_URL = "https://api.buffer.com"
ORGANIZATIONS = "query { account { organizations { id } } }"
CHANNELS = """
query Channels($organization: OrganizationId!) {
  channels(input: {organizationId: $organization}) {
    id name service isDisconnected isLocked
  }
}
"""


async def _query(
    client: httpx.AsyncClient, key: str, query: str, variables: dict[str, str] | None = None,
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


async def verify_buffer_channel(
    client: httpx.AsyncClient, key: str, handle: str,
) -> dict[str, str]:
    try:
        profile = await _query(client, key, ORGANIZATIONS)
        account = profile["account"]
        if not isinstance(account, dict) or not isinstance(account.get("organizations"), list):
            return {"state": "unavailable"}
        channels: dict[str, bool] = {}
        for organization in account["organizations"]:
            if not isinstance(organization, dict) or not isinstance(organization.get("id"), str):
                return {"state": "unavailable"}
            result = await _query(client, key, CHANNELS, {"organization": organization["id"]})
            entries = result.get("channels")
            if not isinstance(entries, list):
                return {"state": "unavailable"}
            for channel in entries:
                if not isinstance(channel, dict):
                    continue
                name, service, channel_id = (
                    channel.get("name"), channel.get("service"), channel.get("id"),
                )
                if (
                    isinstance(name, str) and name.lstrip("@").casefold() == handle.casefold()
                    and isinstance(service, str) and service.casefold() == "substack"
                    and isinstance(channel_id, str) and channel_id
                ):
                    channels[channel_id] = (
                        channel.get("isDisconnected") is False and channel.get("isLocked") is False
                    )
    except httpx.HTTPStatusError as error:
        if error.response.status_code in {401, 403}:
            return {"state": "rejected"}
        return {"state": "unavailable"}
    except (httpx.RequestError, ValueError, KeyError):
        return {"state": "unavailable"}
    if len(channels) > 1:
        return {"state": "ambiguous"}
    if not channels:
        return {"state": "channel_not_found"}
    if not next(iter(channels.values())):
        return {"state": "channel_unavailable"}
    return {"state": "verified", "handle": handle}
