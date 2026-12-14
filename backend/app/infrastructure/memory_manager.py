"""Persistent, agent-scoped semantic memory with local CPU embeddings."""
from __future__ import annotations

import os
import time
from threading import RLock
from typing import Any
from uuid import NAMESPACE_URL, uuid4, uuid5

COLLECTIONS = ("agent_memory", "agent_relations")
# Keep the former transcript collection offline so the reset is reversible.
_STORAGE_NAMES = {"agent_memory": "artemis_selected_memories"}
_IMAGE_COLLECTION = "artemis_image_context"
MEMORY_MAP_LIMIT = 300
MODEL = "sentence-transformers/all-MiniLM-L6-v2"


class MemoryManager:
    """Lazy initialization keeps unrelated requests independent of model loading.

    An injected encoder supports offline tests. Production always uses MiniLM.
    All IDs and queries are scoped to the authenticated calling agent.
    """

    def __init__(self, path: str | None = None, *, encoder: Any = None) -> None:
        self.path: str = path or os.environ.get("ARTEMIS_MEMORY_DIR", "/data/memory")
        self._encoder = encoder
        self._client: Any = None
        self._collections: dict[str, Any] = {}
        self._lock = RLock()

    def _collection(self, name: str) -> Any:
        if name not in (*COLLECTIONS, "mystic", "flow", _IMAGE_COLLECTION):
            raise ValueError("Colección de memoria no válida.")
        if self._client is None:
            import chromadb
            from chromadb.config import Settings

            self._client = chromadb.PersistentClient(
                path=self.path, settings=Settings(anonymized_telemetry=False),
            )
            for collection in (*COLLECTIONS, "mystic", "flow", _IMAGE_COLLECTION):
                self._collections[collection] = self._client.get_or_create_collection(
                    _STORAGE_NAMES.get(collection, collection),
                    embedding_function=None, metadata={"hnsw:space": "cosine"},
                )
        return self._collections[name]

    def legacy_personas(self) -> list[dict[str, Any]]:
        with self._lock:
            self._collection("agent_memory")
            if not any(item.name == "agent_persona" for item in self._client.list_collections()):
                return []
            legacy = self._client.get_collection("agent_persona").get(
                include=["documents", "metadatas"],
            )
            return [
                {**(metadata or {}), "text": document}
                for document, metadata in zip(legacy["documents"], legacy["metadatas"], strict=True)
            ]

    def retire_legacy_personas(self) -> None:
        with self._lock:
            self._collection("agent_memory")
            if any(item.name == "agent_persona" for item in self._client.list_collections()):
                self._client.delete_collection("agent_persona")

    def _embed(self, text: str) -> Any:
        if self._encoder is None:
            from sentence_transformers import SentenceTransformer

            self._encoder = SentenceTransformer(
                os.getenv("ARTEMIS_EMBEDDING_MODEL_PATH", MODEL), device="cpu",
                local_files_only=os.getenv("ARTEMIS_EMBEDDINGS_OFFLINE", "false") == "true",
            )
        return self._encoder.encode([text], normalize_embeddings=True).tolist()

    @staticmethod
    def _validate(agent: str, value: str) -> None:
        if not agent.strip() or not value.strip() or len(value) > 16000:
            raise ValueError("Agente y texto/ID obligatorios; máximo 16000 caracteres.")

    def remember(self, collection: str, agent: str, text: str, *,
                 scope: tuple[str, str] | None = None) -> str:
        self._validate(agent, text)
        if collection not in (*COLLECTIONS, "mystic", "flow"):
            raise ValueError("Colección de memoria no válida.")
        if collection not in COLLECTIONS:
            raise PermissionError("Las políticas no se modifican mediante recuerdos.")
        with self._lock:
            target = self._collection(collection)
            embedding = self._embed(text)
            memory_id = str(uuid4())
            metadata = {"agent": agent, "created_at": time.time()}
            if scope:
                metadata.update(channel=scope[0], conversation_id=scope[1])
            target.add(ids=[memory_id], documents=[text], embeddings=embedding,
                       metadatas=[metadata])
            return memory_id

    def remember_event(self, agent: str, event_id: str, text: str,
                       metadata: dict[str, str]) -> str:
        """Store selected memories and temporary image indexes idempotently."""
        self._validate(agent, text)
        slot = metadata.get("profile_slot")
        identity = (
            f"{metadata['channel']}:{metadata['conversation_id']}:{slot}" if slot else event_id
        )
        key = str(uuid5(NAMESPACE_URL, f"artemis-event:{agent}:{identity}"))
        with self._lock:
            image = metadata.get("kind") == "image"
            target = self._collection(_IMAGE_COLLECTION if image else "agent_memory")
            if image:
                self._purge_expired_images(target)
            existing = target.get(ids=[key], include=["metadatas"])["metadatas"]
            if not existing or (slot and existing[0]["created_at"] < metadata["created_at"]):
                target.upsert(ids=[key], documents=[text], embeddings=self._embed(text),
                              metadatas=[{**metadata, "agent": agent,
                                          "source": "image_context" if image else "selected"}])
        return key

    def profile_memories(self, agent: str, channel: str, conversation: str) -> list[str]:
        with self._lock:
            target = self._collection("agent_memory")
            scope = self._scope(agent, (channel, conversation))
            result = target.get(where={"$and": [scope, {"kind": "profile"}]},
                                include=["documents", "metadatas"], limit=3)
        return [text for _, text in sorted(
            (metadata["profile_slot"], text) for text, metadata in
            zip(result["documents"], result["metadatas"], strict=True)
        )]

    @staticmethod
    def _purge_expired_images(target: Any) -> None:
        result = target.get(where={"kind": "image"}, include=["metadatas"])
        expired = [key for key, meta in zip(result["ids"], result["metadatas"], strict=True)
                   if float(meta.get("expires_at", "inf")) <= time.time()]
        if expired:
            target.delete(ids=expired)

    @staticmethod
    def _scope(agent: str, scope: tuple[str, str] | None) -> dict[str, Any]:
        if scope is None:
            return {"agent": agent}
        return {"$and": [{"agent": agent}, {"channel": scope[0]},
                         {"conversation_id": scope[1]}]}

    def update(self, collection: str, agent: str, memory_id: str, text: str, *,
               scope: tuple[str, str] | None = None) -> bool:
        self._validate(agent, memory_id)
        self._validate(agent, text)
        if collection not in COLLECTIONS:
            raise ValueError("Colección de memoria no válida.")
        with self._lock:
            target = self._collection(collection)
            if not target.get(ids=[memory_id], where=self._scope(agent, scope), include=[])["ids"]:
                return False
            target.update(ids=[memory_id], documents=[text], embeddings=self._embed(text))
            return True

    def search(self, collection: str, agent: str, text: str,
               limit: int = 5, *, scope: tuple[str, str] | None = None) -> list[dict[str, Any]]:
        self._validate(agent, text)
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ValueError("El límite debe estar entre 1 y 50.")
        with self._lock:
            target = self._collection(collection)
            where = self._scope(agent, scope)
            if not target.get(where=where, limit=1, include=[])["ids"]:
                return []
            result = target.query(
                query_embeddings=self._embed(text), n_results=limit,
                where=where, include=["documents", "distances"],
            )
            return [
                {"id": memory_id, "text": document, "distance": distance}
                for memory_id, document, distance in zip(
                    result["ids"][0], result["documents"][0], result["distances"][0],
                    strict=True,
                )
            ]

    def search_images(self, agent: str, scope: str, text: str) -> list[dict[str, Any]]:
        with self._lock:
            target = self._collection(_IMAGE_COLLECTION)
            self._purge_expired_images(target)
            if not target.count():
                return []
            result = target.query(
                query_embeddings=self._embed(text), n_results=3,
                where={"$and": [{"agent": agent}, {"scope": scope}, {"kind": "image"}]},
                include=["metadatas", "distances"],
            )
            return [{"image_id": meta["image_id"], "distance": distance}
                    for meta, distance in zip(result["metadatas"][0], result["distances"][0],
                                              strict=True)]

    def context_memories(self, agent: str, channel: str, conversation: str,
                         text: str, limit: int) -> list[dict[str, Any]]:
        with self._lock:
            target = self._collection("agent_memory")
            scope = self._scope(agent, (channel, conversation))
            if not target.get(where=scope, limit=1, include=[])["ids"]:
                return []
            result = target.query(query_embeddings=self._embed(text), n_results=limit,
                                  where=scope, include=["documents", "distances", "metadatas"])
        return [
            {**metadata, "text": document, "distance": distance}
            for document, distance, metadata in zip(
                result["documents"][0], result["distances"][0], result["metadatas"][0],
                strict=True,
            )
        ]

    def recent_memories(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._lock:
            target = self._collection("agent_memory")
            result = target.get(offset=max(0, target.count() - limit), limit=limit,
                                include=["documents", "metadatas"])
        return [
            {"id": key, "text": text, "metadata": metadata}
            for key, text, metadata in zip(
                result["ids"], result["documents"], result["metadatas"], strict=True,
            )
        ]

    def browse(self, collection: str, agent: str | None = None,
               offset: int = 0, limit: int = 20) -> dict[str, Any]:
        """Read a bounded page for the authenticated administrative panel, without encoding."""
        if offset < 0 or not 1 <= limit <= MEMORY_MAP_LIMIT:
            raise ValueError("Paginación no válida.")
        with self._lock:
            target = self._collection(collection)
            filters = {"agent": agent} if agent else None
            # Count the selected scope without reading document or vector payloads.
            total = len(target.get(where=filters, include=[])["ids"]) if agent else target.count()
            result = target.get(where=filters, offset=offset, limit=limit,
                                include=["documents", "metadatas", "embeddings"])
            embeddings = result["embeddings"]
            return {"total": total, "offset": offset, "limit": limit, "items": [
                {"id": key, "text": result["documents"][i],
                 "metadata": result["metadatas"][i],
                 "embedding": embeddings[i].tolist() if embeddings is not None else []}
                for i, key in enumerate(result["ids"])
            ]}

    def explore(self, collection: str, *, agent: str | None, text: str | None,
                memory_id: str | None, ids: list[str] | None) -> list[dict[str, Any]]:
        """Find neighbors in the selected administrative memory scope."""
        with self._lock:
            target = self._collection(collection)
            if not target.count() or ids == []:
                return []
            filters = {"agent": agent} if agent else None
            if memory_id:
                origin = target.get(ids=[memory_id], where=filters, include=["embeddings"])
                if not origin["ids"]:
                    return []
                embeddings = origin["embeddings"]
            else:
                if text is None:
                    raise ValueError("Indica un recuerdo o un texto de búsqueda.")
                embeddings = self._embed(text)
            result = target.query(
                query_embeddings=embeddings, where=filters, ids=ids,
                n_results=9 if memory_id else 8, include=["documents", "distances"],
            )
            return [
                {"id": key, "text": document, "distance": distance}
                for key, document, distance in zip(
                    result["ids"][0], result["documents"][0], result["distances"][0], strict=True,
                )
                if key != memory_id
            ][:8]

    def forget(self, collection: str, agent: str, memory_id: str) -> bool:
        self._validate(agent, memory_id)
        if collection not in (*COLLECTIONS, "mystic", "flow"):
            raise ValueError("Colección de memoria no válida.")
        if collection not in COLLECTIONS:
            raise PermissionError("Las políticas no se borran mediante recuerdos.")
        with self._lock:
            target = self._collection(collection)
            found = target.get(ids=[memory_id], where={"agent": agent})["ids"]
            if not found:
                return False
            target.delete(ids=found, where={"agent": agent})
            return True
