from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError

from app.agents.usgs import UsgsAgent, format_result, query_from_text
from app.domain.models import AgentRequest, Channel, IncomingMessage
from app.domain.skills import USGS_CAPABILITY
from app.infrastructure.usgs_places import PlaceError, resolve_place
from app.tools import usgs
from app.tools.usgs import Query, location, search

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)


def event(identifier: str, x: float, y: float) -> dict:
    return {
        "id": identifier,
        "geometry": {"coordinates": [x, y, 12.5]},
        "properties": {
            "place": "Test region", "mag": 4.2, "magType": "ml", "time": 1796126400000,
            "felt": 8, "mmi": 3, "status": "reviewed", "types": ",shakemap,",
        },
    }


def test_queries_combine_dates_location_and_magnitude():
    query = query_from_text(
        "Últimos 3 temblores en Costa Rica entre 2026-11-01 y 2026-11-15 de magnitud 4,5", NOW,
    )
    assert (query.place, query.start, query.end, query.limit, query.min_magnitude) == (
        "costa rica", "2026-11-01", "2026-11-15", 3, 4.5,
    )
    start, end = query.dates(NOW)
    assert start.isoformat() == "2026-11-01T00:00:00+00:00"
    assert end.isoformat() == "2026-11-15T23:59:59.999999+00:00"
    assert query_from_text("Sismos en Chile ayer", NOW).start == "2026-11-30"
    assert query_from_text("Últimos sismos en las últimas 12 horas", NOW).past_hours == 12
    with pytest.raises(ValidationError):
        Query(start="2026-11-15", end="2026-11-01")


def test_named_city_uses_radius_and_disambiguates_country():
    with pytest.raises(PlaceError, match="varios lugares"):
        resolve_place("San José")
    label, params, boundary = location(Query(place="San José, Costa Rica", radius_km=80))
    assert label == "San José, Costa Rica · radio 80 km"
    assert params == {"latitude": pytest.approx(9.94, abs=.04),
                      "longitude": pytest.approx(-84.08, abs=.04), "maxradiuskm": 80}
    assert boundary is None


@pytest.mark.asyncio
async def test_country_excludes_offshore_epicenters_and_fetches_more_results(monkeypatch):
    monkeypatch.setattr(usgs, "_PAGE_SIZE", 2)
    page_requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        page_requests.append(params["offset"])
        assert params["eventtype"] == "earthquake"
        assert params["orderby"] == "time"
        assert params["minmagnitude"] == "3.0"
        assert "minlatitude" in params
        if params["offset"] == "1":
            records = [event("outside1", -84.9, 8.7), event("outside2", -85.1, 8.7)]
        else:
            records = [event("inside1", -84.08, 9.94)]
        return httpx.Response(200, json={"features": records})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        query = Query(place="Costa Rica", land_only=True, min_magnitude=3, limit=1)
        result = await search(query, client, NOW)
    assert page_requests == ["1", "3"]
    assert [item.id for item in result.events] == ["inside1"]
    response = format_result(result)
    for expected in ("1 sismo", "Profundidad 12.5 km", "MMI 3", "ShakeMap", "eventpage/inside1"):
        assert expected in response


@pytest.mark.asyncio
async def test_event_details_and_empty_result():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("eventid") == "us1":
            item = event("us1", 10, 20)
            item["properties"]["types"] = None
            item["properties"]["products"] = {"moment-tensor": []}
            return httpx.Response(200, json=item)
        return httpx.Response(204)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        detail = await search(Query(event_id="us1"), client, NOW)
        empty = await search(Query(), client, NOW)
    assert "tensor de momento" in format_result(detail)
    assert "No encontré sismos" in format_result(empty)


@pytest.mark.asyncio
async def test_agent_passes_structured_filters_to_read_only_tool():
    payload = {
        "label": "Mundo", "events": [event("us1", 10, 20)], "start": None, "end": None,
    }
    tool_result = SimpleNamespace(output={"page": usgs.SearchResult.model_validate(payload)
                                          .model_dump_json()})
    tools = SimpleNamespace(invoke=AsyncMock(return_value=tool_result))
    agent = UsgsAgent(tools)
    message = IncomingMessage(
        channel=Channel(name="whatsapp", allowed_capabilities=[USGS_CAPABILITY]),
        conversation_id=uuid4(), content="USGS últimos 3 temblores en Chile",
    )
    assert agent.select(message) == USGS_CAPABILITY
    response = await agent.run(AgentRequest(message=message, execution_id=uuid4(), node_id="test"))
    call = tools.invoke.await_args.args[0]
    assert call.tool_name == "usgs.query"
    assert call.input["place"] == "chile"
    assert call.input["limit"] == 3
    assert "eventpage/us1" in response.result.content


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("command", "expected_start", "status"),
    [
        ("Últimos 5 sismos en Costa Rica", "2000-01-01T00:00:00.000+00:00", 200),
        ("Sismos en Costa Rica ayer", "2026-11-30T00:00:00.000+00:00", 204),
    ],
)
async def test_costa_rica_includes_coast_and_preserves_explicit_period(
    command, expected_start, status,
):
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        requests.append(request)
        assert params["format"] == "geojson"
        assert params["starttime"] == expected_start
        assert float(params["minlatitude"]) == 8
        assert float(params["maxlatitude"]) == 11.3
        assert float(params["minlongitude"]) == -86
        assert float(params["maxlongitude"]) == -82.5
        return (
            httpx.Response(200, json={"features": [event("offshore", -85.5, 8.1)]})
            if status == 200 else httpx.Response(204)
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await search(query_from_text(command, NOW), client, NOW)
    assert len(requests) == 1
    assert result.label == "Costa Rica y alrededores"
    assert [item.id for item in result.events] == (["offshore"] if status == 200 else [])
    assert query_from_text("Sismos en Costa Rica solo en tierra", NOW).land_only
