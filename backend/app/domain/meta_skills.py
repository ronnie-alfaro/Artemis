"""Describe built-in behavior separately from executable skill contracts."""
from collections.abc import Awaitable, Callable
from uuid import UUID

from app.domain.curiosity import CAPABILITY as CURIOSITY_CAPABILITY

ScheduleLookup = Callable[[str, str, UUID], Awaitable[int | None]]


def meta_skills(allowed: list[str], daily: int | None = None) -> str:
    if daily is None:
        schedule = "No puedo confirmar la programación de este chat."
    elif daily == 0:
        schedule = "No hay revisiones programadas para este chat."
    elif daily == 1:
        schedule = "Este chat tiene una revisión diaria."
    else:
        schedule = f"Este chat tiene {daily} revisiones diarias."
    curiosity = (
        "disponible para consultar APIs de lectura"
        if CURIOSITY_CAPABILITY in allowed else "sin permiso en este chat"
    )
    return (
        "Meta-habilidades de Artemis\n"
        "• Conversación natural está integrada.\n"
        "• Introspección consulta la identidad activa, sus rasgos, límites y evolución. "
        "Solo lectura. Experiencias y propuestas del chat requieren Memoria.\n"
        "• Autonomía está integrada y no requiere asignación. "
        f"{schedule} Retoma proyectos aunque no haya mensajes nuevos, propone mejoras "
        "y consulta fuentes de lectura autorizadas. Solo avisa si aporta algo concreto. "
        "Se configura en Habilidades → Meta-habilidades → Autonomía, no por chat.\n"
        f"• Curiosidad está {curiosity}."
    )
