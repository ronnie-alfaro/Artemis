"""Prepare scoped context in the API and delegate prompt construction to Rust."""
import asyncio
import re
from collections.abc import Mapping
from datetime import datetime
from hashlib import sha256
from time import time
from typing import Any

from app.application.substack_chat import editorial_notice
from app.domain.context_builder import ContextInput, ContextSettings
from app.domain.meta_skills import meta_skills
from app.domain.whatsapp import DEFAULT_PERSONA
from app.infrastructure.context_store import ContextStore
from app.infrastructure.memory_manager import MemoryManager

_SECRET = re.compile(
    r"(?i)\b(?:bearer\s+[\w.+=/-]{12,}|(?:api[_ -]?key|password|secret|token)\s*[:=]"
    r"\s*[^\s,\"']{8,}|(?:gh[pousr]_|github_pat_|sk-)[\w-]{16,})"
)


def redact(value: Any) -> Any:
    if isinstance(value, str):
        return _SECRET.sub("[credencial omitida]", value)
    if isinstance(value, list):
        return [redact(item) for item in value]
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items()}
    return value


def digest(text: str) -> str:
    return sha256(text.encode()).hexdigest()


def propose_core(original: str, maximum: int = 150) -> str:
    # Use complete sentences when possible and preserve the first identity clause.
    limit = maximum * 3
    sentences = re.split(r"(?<=[.!?])\s+|\n+", original.strip())
    chosen: list[str] = []
    for sentence in sentences:
        if len((" ".join([*chosen, sentence])).encode()) <= limit:
            chosen.append(sentence)
    if not chosen or chosen[0] != sentences[0]:
        truncated = original.encode()[:limit].decode(errors="ignore")
        return truncated.rsplit(" ", 1)[0] or truncated
    return " ".join(chosen)


def behavior(instructions: str, allowed: list[str], daily: int | None, identity: str) -> str:
    if identity:
        instructions = instructions.removeprefix("Eres el asistente de Artemis. ")
    return (
        instructions + "\nAl describir tus capacidades incluye las meta-habilidades. "
        "Su estado actual prevalece sobre el historial. No son comandos adicionales.\n"
        + meta_skills(allowed, daily) + ("\n" + identity if identity else "")
    )


def recall_allowed(settings: dict[str, ContextSettings]) -> bool:
    return all(s.semantic_memory and s.max_memories and s.components["memory"].enabled
               and s.components["memory"].recovery != "never" for s in settings.values())


class ContextSource:
    def __init__(self, store: ContextStore, memory: MemoryManager) -> None:
        self.store = store
        self.memory = memory

    async def memories(
        self, row: Mapping[str, Any], text: str, settings: ContextSettings,
    ) -> list[str]:
        policy = settings.components["memory"]
        if (not settings.semantic_memory or not settings.max_memories
                or not policy.enabled or policy.recovery == "never"):
            return []
        scope = (row["bot"], row["channel"], str(row["conversation"]))
        try:
            profile = await asyncio.wait_for(
                asyncio.to_thread(self.memory.profile_memories, *scope), timeout=2,
            )
        except Exception:
            profile = []
        notes = [redact(note) for note in profile[:settings.max_memories]]
        topic = text.strip(" ¿?¡!.…").casefold()
        if (len(topic) < 3 or topic in {"hola", "gracias", "vale", "bien", "perfecto", "listo"}
                or len(notes) >= settings.max_memories):
            return notes
        try:
            matches = await asyncio.wait_for(asyncio.to_thread(
                self.memory.context_memories, *scope, text[:2000], settings.max_memories * 3,
            ), timeout=2)
        except Exception:
            return notes
        scored = []
        for item in matches:
            if item.get("kind") == "profile":
                continue
            similarity = 1 - item["distance"]
            if policy.recovery != "always" and similarity < settings.memory_threshold:
                continue
            try:
                stamp = item["created_at"]
                created = (float(stamp) if isinstance(stamp, (float, int))
                           else datetime.fromisoformat(stamp).timestamp())
            except (ValueError, TypeError, KeyError):
                created = 0
            recency = 1 / (1 + max(0, time() - created) / 86400 / 30)
            importance = 0.05 if item.get("kind") in {"learning", "requested"} else 0
            scored.append((similarity + settings.memory_recency * recency + importance,
                           redact(item["text"][:900])))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return (notes + [note for _, note in scored])[:settings.max_memories]

    async def prepare(
        self, row: Mapping[str, Any], context: dict[str, Any], instructions: str,
        settings: dict[str, ContextSettings], *, persist: bool,
    ) -> tuple[dict[str, Any], str, bool]:
        # Retrieve bounded candidates using the least restrictive requested settings.
        entries = list(settings.values())
        history_options = max(entries, key=lambda item: item.recent_turns)
        history, summary, summarized = await self.store.history(
            row, history_options, persist=persist,
        )
        # Tool payloads stay in the summary checkpoint. The model already saw them as the reply.
        history = [
            {key: value for key, value in turn.items() if key != "context_results"}
            for turn in history
        ]
        extended = context["persona"] or DEFAULT_PERSONA
        max_core = min(item.components["core"].maximum for item in entries)
        core = context.get("persona_core") or propose_core(extended, max_core)
        revision = digest(f"{extended}\0{core}")
        memory_options = min(entries, key=lambda item: (
            not item.semantic_memory, item.memory_threshold, -item.max_memories,
        ))
        memories = await self.memories(row, context["message"], memory_options)
        runtime_settings = {}
        for provider, options in settings.items():
            effective = options.runtime()
            if options.adaptive_calibration:
                overhead = await self.store.calibration(row["channel"], row["bot"], provider)
                spare = options.budget - options.response_reserve - options.tool_reserve
                spare -= options.safety_margin + 512
                effective["safety_margin"] += min(overhead, max(0, spare), 3000)
            runtime_settings[provider] = effective
        if not context.get("behavior_included"):
            allowed = context.get("allowed", [s["capability"] for s in context["skills"]])
            instructions = behavior(
                instructions, allowed, context.get("daily"), context.get("identity", ""),
            )
        inventory = ", ".join(context.get(
            "assigned_skills", [skill["capability"] for skill in context["skills"]],
        ))
        instructions += (
            f"\nHabilidades asignadas: {inventory or 'ninguna'}. "
            "Si preguntan qué puedes hacer, enuméralas todas. "
            "Si un contrato no aparece, la habilidad sigue asignada."
        )
        if notice := editorial_notice(context["skills"]):
            instructions += " " + notice
        # Only the live, filtered catalog can supply contracts. The inventory may
        # also include skills suspended after an external read.
        required_tools = (
            [skill["capability"] for skill in context["skills"]]
            if context["actions_remaining"] > 0 else []
        )
        data = ContextInput(
            core=core, extended=extended, instructions=instructions, history=history,
            greeting=context["greeting"], message=context["message"],
            image_context=context["image_context"], summary=summary, memories=memories,
            skills=context["skills"], observations=context["observations"],
            approvals=context.get("approvals", []), actions_remaining=context["actions_remaining"],
            required_tools=required_tools,
            settings=runtime_settings,
        )
        return redact(data.model_dump()), revision, summarized
