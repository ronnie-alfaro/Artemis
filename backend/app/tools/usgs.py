from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import httpx
from pydantic import BaseModel, Field, ValidationError, model_validator

from app.domain.models import RiskLevel, Tool, ToolInvocation, ToolResult
from app.domain.tool_calling import Arguments
from app.infrastructure.usgs_places import City, Country, resolve_place

URL = "https://earthquake.usgs.gov/fdsnws/event/1/query"
_ISO_DATE = r"^\d{4}-\d{2}-\d{2}$"
_ID = r"^[A-Za-z0-9_-]{1,48}$"
_PAGE_SIZE = 150
_MAX_PAGES = 5
_COSTA_RICA_REGION = {
    "minlatitude": 8.0, "maxlatitude": 11.3,
    "minlongitude": -86.0, "maxlongitude": -82.5,
}
_COSTA_RICA_CATALOG_START = datetime(2000, 1, 1, tzinfo=UTC)


class Query(Arguments):
    place: str | None = Field(default=None, min_length=2, max_length=100)
    country: str | None = Field(default=None, min_length=2, max_length=80)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    radius_km: float | None = Field(default=None, gt=0, le=2000)
    land_only: bool = False
    start: str | None = Field(default=None, pattern=_ISO_DATE)
    end: str | None = Field(default=None, pattern=_ISO_DATE)
    past_hours: int | None = Field(default=None, ge=1, le=24 * 366)
    min_magnitude: float | None = Field(default=None, ge=-2, le=10)
    limit: int = Field(default=5, ge=1, le=20)
    event_id: str | None = Field(default=None, pattern=_ID)

    @model_validator(mode="after")
    def validate_filters(self) -> Query:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Indica ambas coordenadas: latitud y longitud.")
        if self.latitude is not None and (self.place or self.country):
            raise ValueError("Elige un lugar por nombre o coordenadas.")
        if (self.radius_km is not None and self.latitude is None
                and not (self.place or self.country)):
            raise ValueError("El radio necesita una ciudad o coordenadas.")
        if self.land_only and not (self.place or self.country):
            raise ValueError("El filtro de epicentros en tierra necesita un país.")
        if self.past_hours and (self.start or self.end):
            raise ValueError("Elige un periodo relativo o fechas de calendario.")
        start = date.fromisoformat(self.start) if self.start else None
        end = date.fromisoformat(self.end) if self.end else None
        if start and end and start > end:
            raise ValueError("La fecha inicial debe ser anterior o igual a la final.")
        if self.event_id and any(value is not None for value in (
            self.place, self.country, self.latitude, self.start, self.end, self.past_hours,
            self.min_magnitude, self.radius_km,
        )):
            raise ValueError("Consulta el ID del evento por separado.")
        return self

    def dates(self, now: datetime) -> tuple[datetime, datetime]:
        end = (datetime.combine(date.fromisoformat(self.end), time.max, tzinfo=UTC)
               if self.end else now)
        start = (datetime.combine(date.fromisoformat(self.start), time.min, tzinfo=UTC)
                 if self.start else end - timedelta(hours=self.past_hours or 24 * 7))
        return start, end


class Properties(BaseModel):
    place: str | None = None
    mag: float | None = None
    magType: str | None = None
    time: int | None = None
    updated: int | None = None
    status: str | None = None
    net: str | None = None
    felt: int | None = None
    cdi: float | None = None
    mmi: float | None = None
    alert: str | None = None
    tsunami: int | None = None
    sig: int | None = None
    nst: int | None = None
    dmin: float | None = None
    rms: float | None = None
    gap: float | None = None
    types: str | None = None
    products: dict[str, Any] | None = Field(default=None, exclude=True)


class Geometry(BaseModel):
    coordinates: tuple[float, float, float]


class Earthquake(BaseModel):
    id: str = Field(pattern=_ID)
    properties: Properties
    geometry: Geometry | None = None


class Collection(BaseModel):
    features: list[Earthquake]


class SearchResult(BaseModel):
    events: list[Earthquake]
    label: str
    start: datetime | None = None
    end: datetime | None = None
    partial: bool = False


class UsgsError(ValueError):
    pass


def _is_costa_rica_region(country: Country | None, query: Query) -> bool:
    return country is not None and country.label == "Costa Rica" and not query.land_only


def location(query: Query) -> tuple[str, dict[str, float], Country | None]:
    if query.latitude is not None and query.longitude is not None:
        radius = query.radius_km or 150
        return f"{query.latitude:g}, {query.longitude:g} · radio {radius:g} km", {
            "latitude": query.latitude, "longitude": query.longitude, "maxradiuskm": radius,
        }, None
    place = query.place or query.country
    if not place:
        return "Mundo", {}, None
    resolved = resolve_place(place, query.country if query.place else None)
    if isinstance(resolved, City):
        if query.land_only:
            raise UsgsError("El filtro de epicentros en tierra necesita un país.")
        radius = query.radius_km or 150
        return f"{resolved.label} · radio {radius:g} km", {
            "latitude": resolved.latitude, "longitude": resolved.longitude, "maxradiuskm": radius,
        }, None
    if query.radius_km is not None:
        raise UsgsError("Para buscar por radio, indica una ciudad o coordenadas.")
    if _is_costa_rica_region(resolved, query):
        return "Costa Rica y alrededores", dict(_COSTA_RICA_REGION), resolved
    west, south, east, north = resolved.search_bounds
    return f"{resolved.label} · epicentros en tierra", {
        "minlatitude": south, "maxlatitude": north,
        "minlongitude": west, "maxlongitude": east,
    }, resolved


async def _fetch(client: httpx.AsyncClient, params: dict[str, str | int | float]) -> httpx.Response:
    response = await client.get(URL, params=params)
    response.raise_for_status()
    return response


async def search(query: Query, client: httpx.AsyncClient, now: datetime) -> SearchResult:
    if query.event_id:
        response = await _fetch(client, {"format": "geojson", "eventid": query.event_id})
        if response.status_code == 204:
            return SearchResult(events=[], label=f"Evento {query.event_id}")
        event = Earthquake.model_validate_json(response.content)
        if event.properties.products and not event.properties.types:
            event.properties.types = ",".join(event.properties.products)
        return SearchResult(events=[event], label=f"Evento {query.event_id}")
    label, coordinates, country = location(query)
    regional = _is_costa_rica_region(country, query)
    boundary = None if regional else country
    start, end = query.dates(now)
    if regional and query.start is None and query.end is None and query.past_hours is None:
        start = _COSTA_RICA_CATALOG_START
    if start > end:
        raise UsgsError("La fecha inicial está después de la final.")
    params: dict[str, str | int | float] = {
        "format": "geojson", "eventtype": "earthquake", "orderby": "time",
        "starttime": start.isoformat(timespec="milliseconds"),
        "endtime": end.isoformat(timespec="milliseconds"),
        "limit": _PAGE_SIZE if boundary else query.limit, **coordinates,
    }
    if query.min_magnitude is not None:
        params["minmagnitude"] = query.min_magnitude
    result = SearchResult(events=[], label=label, start=start, end=end)
    for page in range(_MAX_PAGES if boundary else 1):
        response = await _fetch(client, {**params, "offset": 1 + page * _PAGE_SIZE})
        if response.status_code == 204:
            return result
        items = Collection.model_validate_json(response.content).features
        result.events.extend(item for item in items if boundary is None or (
            item.geometry is not None and boundary.contains(*item.geometry.coordinates[:2])
        ))
        if len(result.events) >= query.limit:
            result.events = result.events[:query.limit]
            return result
        if len(items) < _PAGE_SIZE:
            return result
    result.partial = boundary is not None
    return result


class UsgsTool:
    definition = Tool(
        name="usgs.query",
        description="Consulta sismos mundiales de USGS por lugar, fecha, magnitud o ID del evento.",
        risk_level=RiskLevel.READ,
        requires_approval=False,
        input_example={"place": "Costa Rica", "past_hours": 168, "min_magnitude": 3, "limit": 5},
    )

    async def invoke(self, invocation: ToolInvocation) -> ToolResult:
        query = Query.model_validate(invocation.input)
        try:
            async with httpx.AsyncClient(timeout=6, follow_redirects=False) as client:
                page = await search(query, client, datetime.now(UTC))
        except httpx.HTTPStatusError as error:
            messages = {
                400: "USGS rechazó los filtros. Revisa las fechas y el lugar.",
                404: "USGS no encontró ese evento.",
                429: "USGS alcanzó su límite de consultas. Inténtalo más tarde.",
            }
            raise UsgsError(messages.get(
                error.response.status_code, "USGS no pudo completar la consulta.",
            )) from None
        except (httpx.RequestError, ValidationError):
            raise UsgsError("No pude obtener una respuesta válida de USGS.") from None
        return ToolResult(invocation_id=invocation.id, output={"page": page.model_dump_json()})
