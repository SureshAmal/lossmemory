from __future__ import annotations

from django.conf import settings

from memory.domain.enums import MemoryScope, MemoryType
from memory.repositories import EventRepository, MemoryRepository, ProjectRepository
from memory.services.embedding_service import EmbeddingService
from memory.services.extraction_service import MemoryExtractionService
from memory.services.tracing_service import TracingService


class MemoryWriteService:
    """Handles raw event storage and direct memory creation."""

    def __init__(
        self,
        *,
        projects: ProjectRepository | None = None,
        events: EventRepository | None = None,
        memories: MemoryRepository | None = None,
        embeddings: EmbeddingService | None = None,
        extraction: MemoryExtractionService | None = None,
        tracing: TracingService | None = None,
    ) -> None:
        self.projects = projects or ProjectRepository()
        self.events = events or EventRepository()
        self.memories = memories or MemoryRepository()
        self.embeddings = embeddings or EmbeddingService()
        self.extraction = extraction or MemoryExtractionService(
            memories=self.memories,
            embeddings=self.embeddings,
        )
        self.tracing = tracing or TracingService()

    def store_events(self, payload: dict) -> dict:
        with self.tracing.trace(
            operation="memory.write",
            request_id=payload.get("request_id"),
            input={"project": payload["project"], "message_count": len(payload["messages"])},
            metadata=payload.get("metadata"),
        ) as trace:
            project = self.projects.get_or_create_project(payload["project"])
            session = self.projects.get_or_create_session(
                project=project,
                session_id=payload.get("session"),
                user_id=payload.get("user_id"),
            )
            events = self.events.create_many(
                project=project,
                session=session,
                user_id=payload.get("user_id"),
                source=payload["source"],
                messages=payload["messages"],
                metadata=payload.get("metadata"),
            )
            memory_write = self._handle_memory_write(
                payload=payload,
                events=events,
                project=project,
                session=session,
            )
            usage = {
                "total_tokens": sum(len(message["content"].split()) for message in payload["messages"]),
                "input_tokens": sum(len(message["content"].split()) for message in payload["messages"]),
                "output_tokens": 0,
                "embedding_tokens": memory_write.get("embedding_tokens", 0),
                "estimated": True,
            }
            model_usage = {
                "embedding_model": settings.MEMORY_EMBEDDING_MODEL,
                "extraction_model": settings.MEMORY_EXTRACTION_MODEL if settings.GOOGLE_API_KEY else None,
            }
            trace["event_count"] = len(events)
            trace["extracted_memories"] = memory_write.get("memories_extracted", 0)
            self.tracing.persist(
                trace=trace,
                project=project,
                session=session,
                usage=usage,
                model_usage=model_usage,
                metadata=payload.get("metadata"),
            )
            data = {
                "event_id": str(events[0].id) if events else None,
                "stored_messages": len(events),
                "memory_write": memory_write,
            }
            meta = None
            if payload.get("include_meta", False):
                meta = {
                    "request_id": trace["request_id"],
                    "trace_id": trace["trace_id"],
                    "operation": trace["operation"],
                    "usage": usage,
                    "models": model_usage,
                }
            return {"data": data, "meta": meta}

    def create_memory(self, payload: dict) -> dict:
        project = self.projects.get_or_create_project(payload["project"])
        session = self.projects.get_or_create_session(
            project=project,
            session_id=payload.get("session"),
            user_id=payload.get("user_id"),
        )
        embedding = None
        embedding_model = None
        if payload.get("embed", True):
            embedding = self.embeddings.embed_document(payload["content"])
            embedding_model = settings.MEMORY_EMBEDDING_MODEL
        memory = self.memories.create(
            project=project,
            session=session,
            user_id=payload.get("user_id"),
            scope=payload.get("scope")
            or (MemoryScope.SESSION if session else MemoryScope.PROJECT),
            type=payload.get("type", MemoryType.SEMANTIC),
            content=payload["content"],
            normalized_content=payload["content"].strip().lower(),
            importance_score=payload.get("importance_score", 0.5),
            confidence_score=payload.get("confidence_score", 0.8),
            embedding=embedding,
            embedding_model=embedding_model,
            embedding_dimensions=settings.MEMORY_EMBEDDING_DIMENSIONS,
            metadata=payload.get("metadata", {}),
        )
        return {
            "memory": {
                "id": str(memory.id),
                "project": project.name,
                "session": session.id if session else None,
                "scope": memory.scope,
                "type": memory.type,
                "content": memory.content,
                "importance_score": float(memory.importance_score),
                "confidence_score": float(memory.confidence_score),
                "embedding_status": "completed" if embedding else "skipped",
                "created_at": memory.created_at.isoformat(),
            }
        }

    def _handle_memory_write(
        self,
        *,
        payload: dict,
        events: list,
        project,
        session,
    ) -> dict:
        options = payload.get("memory_write") or {}
        mode = options.get("mode", "background")
        should_extract = options.get("extract", True)
        target_scope = options.get("target_scope") or ("session" if session else "project")
        allowed_types = options.get("allowed_types")
        if not should_extract or mode == "none":
            return {
                "mode": mode,
                "status": "skipped",
                "job_id": None,
                "memories_extracted": 0,
                "embedding_tokens": 0,
            }

        if mode == "background":
            try:
                from memory.tasks import extract_memories

                job = extract_memories.delay(
                    [str(event.id) for event in events],
                    target_scope=target_scope,
                    allowed_types=allowed_types,
                )
                return {
                    "mode": mode,
                    "status": "queued",
                    "job_id": str(job.id),
                    "memories_extracted": 0,
                    "embedding_tokens": 0,
                }
            except Exception:
                mode = "sync"

        stored = self.extraction.extract_and_store(
            events=events,
            project=project,
            session=session,
            user_id=payload.get("user_id"),
            target_scope=target_scope,
            allowed_types=allowed_types,
        )
        embedding_tokens = sum(len(memory.content.split()) for memory in stored)
        return {
            "mode": mode,
            "status": "completed",
            "job_id": None,
            "memories_extracted": len(stored),
            "memory_ids": [str(memory.id) for memory in stored],
            "embedding_tokens": embedding_tokens,
        }
