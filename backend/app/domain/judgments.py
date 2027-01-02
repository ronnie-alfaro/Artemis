"""Evidence-based, deterministic follow-up of a position over time."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

DAYS = (7, 30, 90)
BASELINES = {"juicio", "corrección"}


class Judgment(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    event: Literal["juicio", "corrección", "contradicción", "respaldo", "retiro", "propuesta"]
    ref: int = Field(ge=0, le=5)
    topic: str = Field(default="", max_length=90)
    position: str = Field(default="", max_length=320)
    confidence: int | None = Field(default=None, ge=0, le=100)

    @model_validator(mode="after")
    def check_reference(self) -> Self:
        new = self.event in ("juicio", "propuesta")
        if new != (self.ref == 0) or new != bool(self.topic):
            raise ValueError("Un tema nuevo requiere referencia cero y título")
        if self.event in BASELINES or self.event == "propuesta":
            if len(self.position) < 12:
                raise ValueError("Falta la cita de la posición")
        elif self.position:
            raise ValueError("Este evento no reemplaza la posición")
        return self


def normalize(value: str) -> str:
    return " ".join(value.casefold().split()).strip(" .!?¿¡")


def assess(events: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    """Replay dated evidence. A later correction cannot rewrite an earlier checkpoint."""
    reviews: list[dict[str, Any]] = []
    status = "En observación"
    due = None
    if events[0]["event"] == "propuesta":
        return dict(status="Propuesta", reviews=[], due=None)
    for i, event in enumerate(events):
        if event["event"] not in BASELINES:
            continue
        start = datetime.fromisoformat(event["at"])
        end = now
        closed = False
        supports: list[datetime] = []
        objections: list[datetime] = []
        for item in events[i + 1:]:
            at = datetime.fromisoformat(item["at"])
            if item["event"] in BASELINES or item["event"] == "retiro":
                end, closed = at, True
                break
            if item["event"] == "respaldo":
                supports.append(at)
            elif item["event"] == "contradicción":
                objections.append(at)
        lower = start
        due = None
        for day in DAYS:
            cutoff = start + timedelta(days=day)
            if cutoff > end:
                if not closed:
                    due = cutoff
                break
            positive = sum(lower < at <= cutoff for at in supports)
            negative = sum(lower < at <= cutoff for at in objections)
            outcome = "Contradicción" if negative else "Respaldo" if positive else "Inconcluso"
            reviews.append(dict(baseline=event["id"], day=day, at=cutoff.isoformat(),
                                support=positive, objections=negative, outcome=outcome))
            lower = cutoff
        if closed:
            status = "Retirado"
        elif objections:
            status = "En revisión"
        elif (now >= start + timedelta(days=90) and len(supports) >= 2
              and supports[-1] >= start + timedelta(days=30)
              and supports[-1] - supports[0] >= timedelta(days=7)):
            status = "Consolidado"
        elif supports:
            status = "Con respaldo"
        elif now >= start + timedelta(days=7):
            status = "Inconcluso"
        else:
            status = "En observación"
    return dict(status=status, reviews=reviews, due=due)


def current_position(events: list[dict[str, Any]]) -> str:
    return next(str(e["position"]) for e in reversed(events) if e["position"])


def audit(thread: dict[str, Any]) -> dict[str, Any]:
    """Bound the model view and omit chat identifiers, raw evidence and turn IDs."""
    events = thread["events"]
    latest = events[-1]
    changes = [e for e in events if e["position"]]
    last_objection = next((e for e in reversed(events) if e["event"] == "contradicción"), None)
    return {
        "última_contradicción": {
            "motivo": last_objection["reason"], "fecha": last_objection["at"][:10],
        } if last_objection else None,
        "tema": thread["topic"], "estado": thread["status"],
        "original": changes[0]["position"],
        "anterior": changes[-2]["position"] if len(changes) > 1 else None,
        "última_posición": changes[-1]["position"], "motivo": changes[-1]["reason"],
        "desde": changes[-1]["at"][:10], "confianza_estimada": latest["confidence"],
        "último_evento": latest["event"], "última_evaluación": latest["reason"],
        "fecha": latest["at"][:10], "correcciones": len(changes) - 1,
        "revisiones": [
            {"día": r["day"], "resultado": r["outcome"]}
            for r in thread["reviews"] if r["baseline"] == changes[-1]["id"]
        ],
    }
