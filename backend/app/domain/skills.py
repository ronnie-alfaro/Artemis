from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator


class SkillPresentation(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=240)

    @field_validator("name", "description", mode="before")
    @classmethod
    def trim_text(cls, value: str) -> str:
        return " ".join(value.split()) if isinstance(value, str) else value


TMDB_CAPABILITY = "tmdb.catalog"
GOOGLE_CAPABILITY = "google.workspace"
MEMORY_CAPABILITY = "memory.records"
TERRAQUAKE_CAPABILITY = "terraquake.earthquakes"
USGS_CAPABILITY = "usgs.earthquakes"
MONITOR_CAPABILITY = "monitor.url"
REMINDERS_CAPABILITY = "reminders.schedule"
BROWSER_CAPABILITY = "browser.read"

DEFAULT_PRESENTATIONS = {
    "monitor": SkillPresentation(
        name="Monitor de URL", description="Vigila caídas y palabras clave cada hora o más.",
    ),
    "browser": SkillPresentation(
        name="Playwright", description="Lee páginas públicas HTTPS desde el chat.",
    ),
    "substack": SkillPresentation(
        name="Substack",
        description="Lee Notes, da Me gusta, publica, comenta y responde comentarios.",
    ),
    "reminders": SkillPresentation(
        name="Tareas programadas",
        description="Programa avisos o acciones por fecha, plazo o condición.",
    ),
    "google": SkillPresentation(
        name="Google Workspace", description="Consulta y edita Calendar, Drive y Docs."
    ),
    "memory": SkillPresentation(name="Memoria", description="Busca y edita recuerdos del chat."),
    "terraquake": SkillPresentation(
        name="TerraQuake", description="Consulta sismos y sus datos desde el chat."
    ),
    "usgs": SkillPresentation(
        name="Sismos USGS",
        description="Consulta sismos mundiales por fecha, país, ciudad o coordenadas.",
    ),
    "curiosity": SkillPresentation(
        name="Curiosidad", description="Integra y consulta APIs de lectura desde el chat."
    ),
    "github": SkillPresentation(
        name="GitHub", description="Consulta repositorios, commits, ramas, issues y pull requests."
    ),
    "antigravity": SkillPresentation(
        name="Antigravity", description="Busca, revisa y modifica archivos con Google Antigravity."
    ),
    "codex": SkillPresentation(
        name="Codex", description="Conversa y crea herramientas para Artemis."
    ),
    "tmdb": SkillPresentation(
        name="TMDB", description="Explora películas, series, estrenos y próximos episodios."
    ),
    "seerr": SkillPresentation(
        name="Seerr",
        description="Consulta pendientes y estados, solicita títulos y usa la API de Seerr.",
    ),
    "karakeep": SkillPresentation(name="Karakeep", description="Busca y guarda enlaces."),
    "rtorrent": SkillPresentation(name="rTorrent", description="Consulta y controla torrents."),
    "usenet": SkillPresentation(name="Usenet", description="Busca títulos y gestiona descargas."),
}


def help_target(content: str) -> str | None:
    match = re.fullmatch(r"/?(?:ayuda|help)\s+(.+)", content.strip(), re.IGNORECASE)
    return match.group(1).strip().casefold() if match else None
