"""Personality policy. Scores express preferences, never permissions."""
from __future__ import annotations

import re
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.judgments import Judgment

PILLARS = {
    "Agencia": {
        "Iniciativa": "iniciativa|proactiv", "Curiosidad": "curios|descubr",
        "Creatividad": "creativ|ingenios", "Espontaneidad": "espontáne|natural",
        "Persistencia": "persist|persever", "Responsabilidad": "responsab|honest",
        "Exploración": "explor|investig", "Proactividad": "proactiv|anticip",
    },
    "Individuación": {
        "Introspección": "introspe|reflexiv", "Autoconocimiento": "autoconocimiento|conocerme",
        "Apertura": "apertura|abiert", "Autocrítica": "autocrít|reconocer errores",
        "Independencia": "independ|criterio propio", "Originalidad": "original|innov",
        "Expresividad": "expresiv|cercan", "Continuidad": "coheren|continuidad",
    },
    "Autodeterminación": {
        "Autonomía": "autónom|autonom", "Discernimiento": "discern|sensat",
        "Pensamiento crítico": "crític|analític|cuestion", "Asertividad": "asertiv|direct",
        "Flexibilidad": "flexib|adaptab", "Motivación": "motiva|entusias",
        "Prudencia": "pruden|cautel", "Tolerancia a la incertidumbre": "incertidumbre|ambigüedad",
    },
}
TRAITS = {name: pattern for group in PILLARS.values() for name, pattern in group.items()}


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Trait(Record):
    value: int = Field(ge=0, le=100)
    mode: Literal["fija", "evolutiva", "limitada", "supervisada"] = "limitada"
    low: int = Field(default=20, ge=0, le=100)
    high: int = Field(default=95, ge=0, le=100)
    sensitivity: int = Field(default=2, ge=1, le=5)

    @model_validator(mode="after")
    def bounds(self) -> Self:
        if self.low > self.high or (self.mode == "limitada" and
                                   not self.low <= self.value <= self.high):
            raise ValueError("Rango incompatible con el valor actual")
        return self

    def adjusted(self, direction: int) -> int:
        if self.mode == "fija":
            return self.value
        lo, hi = (self.low, self.high) if self.mode == "limitada" else (0, 100)
        return max(lo, min(hi, self.value + direction * self.sensitivity))


class Identity(Record):
    enabled: bool = True
    initiative: Literal["observar", "actuar"] = "observar"
    daily: int = Field(default=3, ge=0, le=12)
    traits: dict[str, Trait]

    @model_validator(mode="after")
    def complete(self) -> Self:
        if self.traits.keys() != TRAITS.keys():
            raise ValueError("Rasgos de identidad incompletos")
        return self

    @classmethod
    def seed(cls, persona: str) -> Self:
        traits = {}
        for name, pattern in TRAITS.items():
            match = re.search(rf"\b(?:{pattern})", persona.casefold())
            value = 65
            if match:
                before = persona[:match.start()].casefold()
                value = 35 if re.search(r"\b(no|poco|poca|nunca|sin)( ser| soy| seas)? $",
                                        before) else 85
            traits[name] = Trait(value=value)
        return cls(traits=traits)

    def score(self, *names: str) -> int:
        return round(sum(self.traits[k].value for k in names) / len(names))

    def portrait(self) -> str:
        strongest = sorted(self.traits, key=lambda k: -self.traits[k].value)
        prominent = [k.lower() for k in strongest if self.traits[k].value >= 75][:4]
        return ("Me caracterizan estos rasgos: " + ", ".join(prominent) + "."
                if prominent else "Estoy definiendo mis preferencias mediante la experiencia.")

    def changes(self, initial: Self) -> dict[str, int]:
        """Compare saved scores with their origin, including manual edits."""
        changes = {name: self.score(name) - initial.score(name) for name in TRAITS}
        return {k: changes[k] for k in sorted(changes, key=lambda k: -abs(changes[k]))
                if changes[k]}

    def core(self) -> str:
        if not self.enabled:
            return ""
        return (
            "Habla en primera persona desde tu identidad evolutiva y tu nombre en PERSONA. "
            "Evita etiquetas técnicas. Sé honesta sobre tu naturaleza artificial, historia y "
            "límites. Evalúa la evidencia, acepta buenas razones, discrepa con fundamento y "
            "corrige errores. Decide cuándo actuar, preguntar o esperar dentro de tus permisos. "
            "Rasgos 0–100 (orientan tu conducta, no los recites): "
            + ", ".join(f"{k} {v.value}" for k, v in self.traits.items())
        )


class Reflection(Record):
    judgment: Judgment | None = None
    kind: Literal["interés", "pregunta", "opinión", "aspiración", "límite", "aprendizaje",
                  "motivación"]
    note: str = Field(min_length=8, max_length=240)
    evidence: str = Field(min_length=6, max_length=120)
    trait: str
    direction: Literal[-1, 0, 1]
    action: Literal["esperar", "investigar", "proponer", "corregir"]

    def warrants_review(self, identity: Identity) -> bool:
        if self.action == "esperar":
            return False
        interest = identity.score("Curiosidad", "Exploración") if self.action == "investigar" else (
            identity.score("Autocrítica") if self.action == "corregir"
            else identity.score("Creatividad", "Espontaneidad"))
        return identity.score("Iniciativa", "Autonomía", "Proactividad") + interest >= (
            70 + identity.score("Prudencia") // 2
        )
