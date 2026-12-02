from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

CHART_CAPABILITY = "charts.render"
CHART_SKILL = {
    "capability": CHART_CAPABILITY,
    "description": (
        "Genera y adjunta gráficos de datos en WhatsApp. Gráfico, gráfica, graficar, "
        "grafica, grafícame, grafícalos, grafícalas, grafique, plot, chart, visualización."
    ),
    "help": (
        'Usa un comando JSON como {"kind":"bar","title":"Eventos por día",'
        '"labels":["Lun","Mar"],"series":[{"label":"Eventos","values":[3,5]}],'
        '"y_label":"Eventos","caption":"Datos de la semana"}. '
        "Tipos: bar (barras), line (línea). Hasta 40 etiquetas y 4 series, con un valor "
        "numérico por etiqueta. Para graficar resultados de otra habilidad, consulta primero "
        "la fuente y luego usa sus datos en el gráfico. Respeta unidades, filtros y fechas. "
        "Elige un título y pie descriptivos. No inventes cifras ni conviertas datos ausentes "
        "en ceros. Si se pide una demostración, identifica los datos como ficticios."
    ),
}
_CHART_REQUEST = re.compile(r"\b(?:gr[áa]fic\w*|chart|plot|visualizaci[óo]n)\b", re.I)
_CHART_FOLLOWUP = re.compile(
    r"\b(?:magnitud|profundidad|barras|l[íi]nea|solo|entonces|ese|hazlo|adelante)\b", re.I,
)


def chart_requested(message: str, history: Sequence[Mapping[str, object]] = ()) -> bool:
    if _CHART_REQUEST.search(message):
        return True
    if not history or len(message) > 160 or not _CHART_FOLLOWUP.search(message):
        return False
    latest = history[-1]
    return any(
        isinstance(text, str) and _CHART_REQUEST.search(text) is not None
        for text in (latest.get("message"), latest.get("reply"))
    )


ChartLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
ChartValue = Annotated[float, Field(allow_inf_nan=False, ge=-1e12, le=1e12)]


class ChartSeries(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: ChartLabel
    values: list[ChartValue] = Field(min_length=1, max_length=40)


class ChartReply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["bar", "line"]
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    labels: list[ChartLabel] = Field(min_length=1, max_length=40)
    series: list[ChartSeries] = Field(min_length=1, max_length=4)
    x_label: str = Field(default="", max_length=60)
    y_label: str = Field(default="", max_length=60)
    caption: str = Field(default="", max_length=1024)

    @model_validator(mode="after")
    def validate_lengths(self) -> ChartReply:
        if any(len(series.values) != len(self.labels) for series in self.series):
            raise ValueError("Cada serie debe tener un valor por etiqueta")
        return self
