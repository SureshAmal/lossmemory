from __future__ import annotations

from django.conf import settings

from memory.repositories import MemoryRepository, ProjectRepository
from memory.services.embedding_service import EmbeddingService
from memory.services.tracing_service import TracingService


class RetrievalService:
    """Coordinates project/session lookup, embedding, memory search, and response context."""

    def __init__(
        self,
        *,
        projects: ProjectRepository | None = None,
        memories: MemoryRepository | None = None,
        embeddings: EmbeddingService | None = None,
        tracing: TracingService | None = None,
    ) -> None:
        self.projects = projects or ProjectRepository()
        self.memories = memories or MemoryRepository()
        self.embeddings = embeddings or EmbeddingService()
        self.tracing = tracing or TracingService()

    def retrieve(self, payload: dict) -> dict:
        with self.tracing.trace(
            operation="memory.retrieve",
            request_id=payload.get("request_id"),
            input={"project": payload["project"], "query": payload["query"]},
            metadata=payload.get("metadata"),
        ) as trace:
            project = self.projects.get_or_create_project(payload["project"])
            session = self.projects.get_or_create_session(
                project=project,
                session_id=payload.get("session"),
                user_id=payload.get("user_id"),
            )
            query_embedding = self.embeddings.embed_query(payload["query"])
            limit = payload.get("limit") or settings.MEMORY_RETRIEVAL_DEFAULT_LIMIT
            min_score = payload.get("min_score") or settings.MEMORY_RETRIEVAL_MIN_SCORE
            scored_memories = self.memories.retrieve(
                project=project,
                session=session,
                query=payload["query"],
                query_embedding=query_embedding,
                include_project_memory=payload.get("include_project_memory", False),
                include_user_memory=payload.get("include_user_memory", False),
                user_id=payload.get("user_id"),
                types=payload.get("types"),
                limit=limit,
                min_score=min_score,
            )
            memories = [
                self._serialize_memory(memory, score)
                for memory, score in scored_memories
            ]
            data = {
                "scope": self._response_scope(
                    session_id=payload.get("session"),
                    include_project_memory=payload.get("include_project_memory", False),
                ),
                "project": project.name,
                "session": session.id if session else None,
                "context": self._build_context(
                    memories, payload.get("context_format", "bullet")
                ),
                "memories": memories if payload.get("include_raw", True) else [],
            }
            meta = None
            usage = {
                "total_tokens": len(payload["query"].split()),
                "input_tokens": len(payload["query"].split()),
                "output_tokens": 0,
                "embedding_tokens": len(payload["query"].split()),
                "estimated": True,
            }
            model_usage = {
                "embedding_model": settings.MEMORY_EMBEDDING_MODEL,
                "embedding_dimensions": settings.MEMORY_EMBEDDING_DIMENSIONS,
            }
            retrieval = {
                "strategy": "vector_hybrid_ready",
                "limit": limit,
                "returned": len(memories),
                "min_score": min_score,
                "reranked": False,
            }
            self.tracing.persist(
                trace=trace,
                project=project,
                session=session,
                usage=usage,
                model_usage=model_usage,
                retrieval=retrieval,
                metadata=payload.get("metadata"),
            )
            if payload.get("include_meta", False):
                meta = {
                    "request_id": trace["request_id"],
                    "trace_id": trace["trace_id"],
                    "operation": trace["operation"],
                    "project": project.name,
                    "session": session.id if session else None,
                    "scope": data["scope"],
                    "usage": usage,
                    "models": model_usage,
                    "retrieval": retrieval,
                }
            return {"data": data, "meta": meta}

    def _serialize_memory(self, memory, score: float) -> dict:
        return {
            "id": str(memory.id),
            "type": memory.type,
            "scope": memory.scope,
            "content": memory.content,
            "score": round(score, 4),
            "importance_score": float(memory.importance_score),
            "confidence_score": float(memory.confidence_score),
            "created_at": memory.created_at.isoformat(),
            "updated_at": memory.updated_at.isoformat(),
        }

    def _build_context(
        self, memories: list[dict], context_format: str
    ) -> str | list[dict]:
        if context_format == "json":
            return memories
        return "\n".join(f"- {memory['content']}" for memory in memories)

    def _response_scope(
        self, *, session_id: str | None, include_project_memory: bool
    ) -> str:
        if session_id and include_project_memory:
            return "session_plus_project"
        if session_id:
            return "session"
        return "project"
