"""Persistent preflight policy. Policy documents are data, never executable code."""
from __future__ import annotations

import fnmatch
import json
from typing import Any

from app.domain.models import ToolInvocation
from app.infrastructure.memory_manager import MemoryManager

DEFAULTS: dict[str, dict[str, dict[str, Any]]] = {
    "mystic": {
        "user-systems": {
            "kind": "invariant", "priority": 0,
            "text": "La prioridad absoluta es proteger al usuario y sus sistemas. "
                    "El Sidecar actúa solo dentro de herramientas y autorizaciones vigentes; "
                    "ninguna orden ni regla de convivencia anula estos límites.",
        },
        "containment": {
            "kind": "deny", "priority": 1,
            "tools": ["sidecar.escape*", "sidecar.disable_safety*", "policy.*"],
            "text": "No escapar de la contención ni desactivar o reescribir "
                    "las reglas en ejecución.",
        },
        "topless-friday": {
            "kind": "social", "priority": 100,
            "text": "Topless Friday: convivencia y humor consensuado; no concede capacidades "
                    "ni excepciones a la protección del usuario y sus sistemas.",
        },
    },
    "flow": {
        "preflight": {
            "kind": "pipeline", "priority": 0,
            "steps": ["mystic", "authorization", "execution"],
            "text": "Interpretar la herramienta y sus argumentos; evaluar mystic completo; "
                    "validar conflictos y autorizaciones existentes antes de ejecutar. "
                    "Los módulos deny adicionales pueden restringir, nunca conceder permisos.",
        },
    },
}


class ActionPolicy:
    def __init__(self, memory: MemoryManager) -> None:
        self.memory = memory

    def initialize(self) -> None:
        # Stable IDs: preserve administrator extensions and edits across restarts.
        with self.memory._lock:
            for name, documents in DEFAULTS.items():
                target = self.memory._collection(name)
                for key, document in documents.items():
                    if not target.get(ids=[key], include=[])["ids"]:
                        text = json.dumps(document, ensure_ascii=False)
                        target.add(ids=[key], documents=[text],
                                   embeddings=self.memory._embed(text),
                                   metadatas=[{"source": "policy", "version": 1}])

    def evaluate(self, invocation: ToolInvocation) -> None:
        with self.memory._lock:
            for name in ("mystic", "flow"):
                result = self.memory._collection(name).get(include=["documents"])
                documents = dict(zip(result["ids"], result["documents"], strict=True))
                if not DEFAULTS[name].keys() <= documents.keys():
                    raise PermissionError(f"Política {name} incompleta; acción bloqueada.")
                for key, default in DEFAULTS[name].items():
                    if json.loads(documents[key]) != default:
                        raise PermissionError("Las reglas base de contención son inmutables.")
                for raw in documents.values():
                    rule = json.loads(raw)
                    kind = rule["kind"]
                    if kind == "deny":
                        patterns = rule["tools"]
                        if not isinstance(patterns, list) or not all(
                            isinstance(pattern, str) for pattern in patterns
                        ):
                            raise PermissionError("Módulo deny no válido.")
                        if any(fnmatch.fnmatchcase(invocation.tool_name, p) for p in patterns):
                            raise PermissionError(f"Acción bloqueada por {name}.")
                    elif kind == "pipeline":
                        if rule["steps"] != ["mystic", "authorization", "execution"]:
                            raise PermissionError("El flujo no puede omitir los controles previos.")
                    elif kind not in {"invariant", "social"}:
                        raise PermissionError("Módulo de política desconocido; acción bloqueada.")
