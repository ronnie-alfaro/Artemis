from __future__ import annotations

import re
import unicodedata
from datetime import UTC, datetime, timedelta

from app.domain.models import (
    Agent,
    AgentCapability,
    AgentRequest,
    AgentResponse,
    AgentResult,
    IncomingMessage,
    RiskLevel,
    ToolInvocation,
)
from app.domain.skills import USGS_CAPABILITY
from app.infrastructure.usgs_places import PlaceError
from app.tools.registry import ToolRegistry
from app.tools.usgs import Earthquake, Query, SearchResult, UsgsError

HELP = (
    "USGS · Ejemplos: «Últimos 5 temblores», «Sismos en Costa Rica ayer», "
    "«Temblores en San José, Costa Rica, entre 2026-11-01 y 2026-11-15» o «Evento us7000abcd». "
    "Combina lugar, fechas y magnitud mínima. Los días se consultan en UTC; "
    "Costa Rica incluye alrededores y costa. Para limitar a tierra, pide «solo en tierra». "
    "Por ciudad se incluye un radio."
)
_CATALOG_HELP = (
    HELP + " Al llamar la habilidad, envía como comando un objeto JSON con los campos que "
    'correspondan: {"place":"Costa Rica","start":"2026-11-01","end":"2026-11-15",'
    '"min_magnitude":4,"limit":5}. Usa place para ciudad o país y country para '
    "desambiguar una ciudad; alternativamente latitude, longitude y radius_km. Usa past_hours "
    "para un periodo relativo o event_id para un evento específico. Para un día, usa la misma "
    "fecha en start y end. Solo envía fechas o past_hours si se pide un periodo. "
    "«Últimos 5» indica cantidad. En Costa Rica, sin periodo, devuelve los eventos más "
    "recientes del catálogo regional desde 2000. Envía land_only=true solo si el usuario "
    "pide limitar la búsqueda a tierra. Para otros lugares, sin fechas consulta la última semana."
)
_SEISMIC = re.compile(r"\b(?:sismos?|terremotos?|temblores?|seismos?|actividad sismica)\b")
_EVENT = re.compile(r"\b(?:evento|id)\s+([a-z][a-z0-9_-]*\d[a-z0-9_-]*)\b")
_PLACE = re.compile(
    r"\b(?:en|cerca de)\s+(?!los\b|las\b)(.+?)(?=\s+"
    r"(?:hoy\b|ayer\b|entre\b|desde\b|hasta\b|este\s+mes\b|del\s+\d|solo\s+en\s+tierra|"
    r"el\s+\d|ultim[oa]s?\b|de\s+magnitud\b|"
    r"con\s+(?:magnitud|radio)\b|a\s+\d+\s*km\b)|[?!.;]|$)"
)
_COORDINATES = re.compile(r"\bcoordenadas?\s+(-?\d+(?:\.\d+)?)\s*[,; ]\s*(-?\d+(?:\.\d+)?)")


def _normalize(text: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFD", text.casefold())
                   if not unicodedata.combining(char))


def query_from_text(text: str, now: datetime) -> Query:
    text = text.strip()
    if text.startswith("{"):
        return Query.model_validate_json(text)
    text = _normalize(text)
    if event := _EVENT.search(text):
        return Query(event_id=event[1])
    params: dict[str, object] = {}
    if count := re.search(r"\b(\d+)\s+(?:ultimos?\s+)?" + _SEISMIC.pattern, text):
        params["limit"] = int(count[1])
    if magnitude := re.search(r"\bmagnitud\s+(?:(?:minima|de)\s+)?(-?\d+(?:[.,]\d+)?)", text):
        params["min_magnitude"] = float(magnitude[1].replace(",", "."))
    if radius := re.search(r"\b(\d+(?:[.,]\d+)?)\s*km\b", text):
        params["radius_km"] = float(radius[1].replace(",", "."))
    if coordinates := _COORDINATES.search(text):
        params["latitude"], params["longitude"] = map(float, coordinates.groups())
    elif place := _PLACE.search(text):
        params["place"] = place[1].strip(" ,")
    if re.search(r"\bsolo en tierra\b", text):
        params["land_only"] = True
    _parse_dates(text, params, now)
    return Query.model_validate(params)


def _parse_dates(text: str, params: dict[str, object], now: datetime) -> None:
    dates = re.findall(r"\b\d{4}-\d{2}-\d{2}\b", text)
    if dates:
        if len(dates) > 2:
            raise ValueError("Indica como máximo dos fechas.")
        if len(dates) == 1 and "desde " in text:
            params["start"] = dates[0]
        else:
            params.update(start=dates[0], end=dates[-1])
    elif relative := re.search(r"\bultim[oa]s?\s+(\d+)\s+(horas?|dias?)\b", text):
        params["past_hours"] = int(relative[1]) * (24 if relative[2].startswith("dia") else 1)
    elif re.search(r"\b(?:hoy|ayer)\b", text):
        day = now.date() - timedelta(days=int(bool(re.search(r"\bayer\b", text))))
        if re.search(r"\bdesde\s+(?:hoy|ayer)\b", text):
            params["start"] = day.isoformat()
        elif re.search(r"\bhasta\s+(?:hoy|ayer)\b", text):
            params["end"] = day.isoformat()
        else:
            params.update(start=day.isoformat(), end=day.isoformat())
    elif re.search(r"\b(?:ultima semana|ultimos siete dias)\b", text):
        params["past_hours"] = 168
    elif re.search(r"\bultim[oa]\s+mes\b", text):
        params["past_hours"] = 24 * 30
    elif "este mes" in text:
        params["start"] = now.date().replace(day=1).isoformat()
    elif re.search(r"\b(?:entre|desde|hasta|pasado|pasada|mes|ano|enero|febrero|marzo|abril|"
                   r"mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)\b", text):
        raise ValueError("Indica las fechas en formato AAAA-MM-DD.")


def _timestamp(milliseconds: int | None) -> str | None:
    if milliseconds is None:
        return None
    return datetime.fromtimestamp(milliseconds / 1000, UTC).strftime("%Y-%m-%d %H:%M:%S UTC")


def _details(event: Earthquake) -> list[str]:
    item = event.properties
    magnitude = f"M {item.mag:g}" if item.mag is not None else "Magnitud sin dato"
    if item.magType:
        magnitude += f" ({item.magType})"
    lines = [f"• {magnitude} · {item.place or 'Ubicación sin dato'}"]
    origin = _timestamp(item.time)
    if origin:
        lines.append(origin)
    if event.geometry:
        longitude, latitude, depth = event.geometry.coordinates
        lines.append(f"Profundidad {depth:g} km · Epicentro {latitude:.4f}, {longitude:.4f}")
    impact = []
    if item.mmi is not None:
        impact.append(f"intensidad estimada MMI {item.mmi:g}")
    if item.cdi is not None:
        impact.append(f"intensidad reportada CDI {item.cdi:g}")
    if item.felt is not None:
        impact.append(f"{item.felt} reportes de percepción")
    if item.alert:
        impact.append(f"PAGER {item.alert}")
    if item.tsunami:
        impact.append("indicador tsunami de USGS")
    if impact:
        lines.append("Impacto · " + " · ".join(impact))
    status = {"reviewed": "revisado", "automatic": "automático"}.get(
        item.status or "", item.status,
    )
    quality = [value for value in (status, f"red {item.net}" if item.net else None) if value]
    for number, label in (
        (item.nst, "estaciones"), (item.gap, "brecha azimutal °"),
        (item.dmin, "estación más cercana °"), (item.rms, "RMS s"), (item.sig, "significancia"),
    ):
        if number is not None:
            quality.append(f"{label} {number:g}")
    if quality:
        lines.append("Registro · " + " · ".join(quality))
    if updated := _timestamp(item.updated):
        lines.append(f"Actualizado {updated}")
    products = set((item.types or "").split(","))
    available = [label for key, label in (
        ("shakemap", "ShakeMap"), ("losspager", "PAGER"), ("dyfi", "reportes de percepción"),
        ("moment-tensor", "tensor de momento"), ("focal-mechanism", "mecanismo focal"),
        ("finite-fault", "modelo de falla"), ("aftershock-forecast", "pronóstico de réplicas"),
    ) if key in products]
    if available:
        lines.append("Productos disponibles · " + " · ".join(available))
    lines.append(f"ID {event.id} · https://earthquake.usgs.gov/earthquakes/eventpage/{event.id}")
    return lines


def format_result(page: SearchResult) -> str:
    count = len(page.events)
    lines = [f"USGS · {page.label} · {count} {'sismo' if count == 1 else 'sismos'}"]
    if page.start and page.end:
        lines.append(f"{page.start:%Y-%m-%d %H:%M} a {page.end:%Y-%m-%d %H:%M} UTC")
    if not page.events:
        lines.append("No encontré sismos con esos filtros.")
    if page.partial:
        lines.append("Búsqueda parcial. Acorta el periodo o sube la magnitud mínima.")
    return "\n\n".join(["\n".join(lines), *("\n".join(_details(event)) for event in page.events)])


class UsgsAgent:
    definition = Agent(
        name="usgs", version="0.1.0", purpose="Consulta el catálogo sísmico mundial de USGS.",
        capabilities=[AgentCapability(
            name=USGS_CAPABILITY,
            description="Temblores recientes o históricos por país, ciudad, coordenadas y fechas; "
                        "incluye magnitud, profundidad, impacto y enlace al evento.",
            help_text=_CATALOG_HELP,
        )],
        risk_level=RiskLevel.READ,
    )

    def __init__(self, tools: ToolRegistry) -> None:
        self._tools = tools

    def select(self, message: IncomingMessage) -> str | None:
        allowed = message.channel.allowed_capabilities
        if allowed and USGS_CAPABILITY not in allowed:
            return None
        text = _normalize(message.content)
        explicit = bool(re.search(r"\busgs\b", text))
        if explicit or (USGS_CAPABILITY in allowed and "terraquake" not in text
                        and (_SEISMIC.search(text) or _EVENT.search(text))):
            return USGS_CAPABILITY
        return None

    async def run(self, request: AgentRequest) -> AgentResponse:
        try:
            query = query_from_text(request.message.content, datetime.now(UTC))
            result = await self._tools.invoke(ToolInvocation(
                tool_name="usgs.query", agent_name=self.definition.name,
                risk_level=RiskLevel.READ, input=query.model_dump(),
            ))
            content = format_result(SearchResult.model_validate_json(result.output["page"]))
        except (UsgsError, PlaceError) as error:
            content = str(error)
        except (ValueError, OverflowError):
            content = "Revisa el lugar, las fechas y el número de resultados. " + HELP
        return AgentResponse(result=AgentResult(
            agent_name=self.definition.name, content=content,
            metadata={"execution_id": str(request.execution_id)},
        ))
