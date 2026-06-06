from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from django.conf import settings

from memory.domain.enums import MemoryScope, MemoryType
from memory.models import FileSource, MemoryEvent, MemoryItem, Project, Session
from memory.repositories import MemoryRepository
from memory.services.embedding_service import EmbeddingService


class ExtractableMessage(Protocol):
    @property
    def role(self) -> str: ...

    @property
    def content(self) -> str: ...


@dataclass(frozen=True)
class ExtractableText:
    role: str
    content: str


class MemoryExtractionService:
    """Extracts atomic memory candidates from raw events and persists useful ones."""

    def __init__(
        self,
        *,
        memories: MemoryRepository | None = None,
        embeddings: EmbeddingService | None = None,
    ) -> None:
        self.memories = memories or MemoryRepository()
        self.embeddings = embeddings or EmbeddingService()

    def extract_and_store(
        self,
        *,
        events: list[MemoryEvent],
        project: Project,
        session: Session | None,
        user_id: str | None,
        target_scope: str,
        allowed_types: list[str] | None = None,
    ) -> list[MemoryItem]:
        if not events:
            return []

        extractable_events = self._extractable_messages_from_events(events)
        candidates = self._extract_candidates(
            events=extractable_events,
            target_scope=target_scope,
        )
        return self._store_candidates(
            candidates=candidates,
            project=project,
            session=session,
            user_id=user_id,
            target_scope=target_scope,
            allowed_types=allowed_types,
            source_event=events[-1],
            source_file=None,
            source_event_ids=[str(event.id) for event in events],
        )

    def extract_text_and_store(
        self,
        *,
        text: str,
        project: Project,
        session: Session | None,
        user_id: str | None,
        target_scope: str,
        source_file: FileSource,
        allowed_types: list[str] | None = None,
    ) -> list[MemoryItem]:
        candidates = self._extract_candidates_from_text(
            text=text,
            target_scope=target_scope,
            source_label=f"file:{str(source_file.file_name)}",
        )
        return self._store_candidates(
            candidates=candidates,
            project=project,
            session=session,
            user_id=user_id,
            target_scope=target_scope,
            allowed_types=allowed_types,
            source_event=None,
            source_file=source_file,
            source_event_ids=[],
        )

    def _store_candidates(
        self,
        *,
        candidates: list[dict],
        project: Project,
        session: Session | None,
        user_id: str | None,
        target_scope: str,
        allowed_types: list[str] | None,
        source_event: MemoryEvent | None,
        source_file: FileSource | None,
        source_event_ids: list[str],
    ) -> list[MemoryItem]:
        allowed = set(allowed_types or MemoryType.values)
        stored: list[MemoryItem] = []
        seen = self._existing_normalized(project=project, session=session)

        for candidate in candidates:
            memory_type = candidate.get("type", MemoryType.SEMANTIC)
            content = str(candidate.get("content", "")).strip()
            if memory_type not in allowed or not self._is_useful(content):
                continue
            normalized = self._normalize(content)
            if normalized in seen:
                continue
            scope = candidate.get("scope") or target_scope
            embedding = self.embeddings.embed_document(content)
            memory = self.memories.create(
                project=project,
                session=session if scope == MemoryScope.SESSION else None,
                user_id=user_id,
                scope=scope,
                type=memory_type,
                content=content,
                normalized_content=normalized,
                importance_score=float(candidate.get("importance_score", 0.6)),
                confidence_score=float(candidate.get("confidence_score", 0.75)),
                source_event=source_event,
                source_file=source_file,
                embedding=embedding,
                embedding_model=settings.MEMORY_EMBEDDING_MODEL,
                embedding_dimensions=settings.MEMORY_EMBEDDING_DIMENSIONS,
                metadata={
                    "extraction_reason": candidate.get("reason", ""),
                    "source_event_ids": source_event_ids,
                    "source_file_id": str(source_file.id) if source_file else None,
                    "extractor": candidate.get("extractor", "deterministic"),
                },
            )
            stored.append(memory)
            seen.add(normalized)

        return stored

    def _extractable_messages_from_events(
        self,
        events: list[MemoryEvent],
    ) -> list[ExtractableMessage]:
        return [
            ExtractableText(role=str(event.role), content=str(event.content))
            for event in events
        ]

    def _extract_candidates_from_text(
        self,
        *,
        text: str,
        target_scope: str,
        source_label: str,
    ) -> list[dict]:
        fake_events: list[ExtractableMessage] = [
            ExtractableText(role=source_label, content=text)
        ]
        return self._extract_candidates(events=fake_events, target_scope=target_scope)

    def _extract_candidates(
        self,
        *,
        events: Sequence[ExtractableMessage],
        target_scope: str,
    ) -> list[dict]:
        if settings.GOOGLE_API_KEY:
            try:
                return self._extract_with_gemini(
                    events=events, target_scope=target_scope
                )
            except Exception:
                pass
        return self._extract_deterministic(events=events, target_scope=target_scope)

    def _extract_with_gemini(
        self,
        *,
        events: Sequence[ExtractableMessage],
        target_scope: str,
    ) -> list[dict]:
        from google import genai
        from google.genai import types

        transcript = "\n".join(f"{event.role}: {event.content}" for event in events)
        prompt = f"""
Extract durable LLM memory from this transcript.

Rules:
- Return only useful long-term facts, decisions, preferences, rules, or workflows.
- Do not store secrets, credentials, API keys, private keys, or payment data.
- Ignore vague chat summaries.
- Use atomic memory statements.
- scope must be "{target_scope}" unless the content clearly belongs elsewhere.
- type must be one of: semantic, episodic, procedural, summary, rule.

Transcript:
{transcript}
"""
        schema = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "type": {"type": "string"},
                    "scope": {"type": "string"},
                    "content": {"type": "string"},
                    "importance_score": {"type": "number"},
                    "confidence_score": {"type": "number"},
                    "reason": {"type": "string"},
                },
                "required": ["type", "scope", "content"],
            },
        }
        client = genai.Client(api_key=settings.GOOGLE_API_KEY)
        response = client.models.generate_content(
            model=settings.MEMORY_EXTRACTION_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0,
                response_mime_type="application/json",
                response_json_schema=schema,
            ),
        )
        raw_text = response.text or "[]"
        parsed = json.loads(raw_text)
        if not isinstance(parsed, list):
            return []
        for item in parsed:
            item["extractor"] = "gemini"
        return parsed

    def _extract_deterministic(
        self,
        *,
        events: Sequence[ExtractableMessage],
        target_scope: str,
    ) -> list[dict]:
        candidates: list[dict] = []
        for event in events:
            for sentence in self._sentences(event.content):
                memory_type = self._classify(sentence)
                if memory_type is None:
                    continue
                candidates.append(
                    {
                        "type": memory_type,
                        "scope": target_scope,
                        "content": sentence,
                        "importance_score": 0.65
                        if memory_type == MemoryType.PROCEDURAL
                        else 0.55,
                        "confidence_score": 0.7,
                        "reason": "Rule-based extraction from durable phrasing.",
                        "extractor": "deterministic",
                    }
                )
        return candidates

    def _sentences(self, content: str) -> list[str]:
        parts = re.split(r"(?<=[.!?])\s+|\n+", content)
        return [part.strip(" -\t") for part in parts if part.strip()]

    def _classify(self, sentence: str) -> str | None:
        lowered = sentence.lower()
        if self._looks_sensitive(lowered):
            return None
        procedural_markers = [
            "must",
            "should",
            "always",
            "never",
            "use ",
            "avoid",
            "prefer",
        ]
        episodic_markers = ["decided", "agreed", "changed", "migrated", "implemented"]
        semantic_markers = [" is ", " are ", " uses ", " has ", " supports "]
        if any(marker in lowered for marker in procedural_markers):
            return "procedural"
        if any(marker in lowered for marker in episodic_markers):
            return "episodic"
        if any(marker in lowered for marker in semantic_markers):
            return "semantic"
        return None

    def _existing_normalized(
        self, *, project: Project, session: Session | None
    ) -> set[str]:
        queryset = self.memories.base_queryset().filter(project=project)
        if session:
            queryset = queryset.filter(session=session)
        return set(
            queryset.exclude(normalized_content__isnull=True).values_list(
                "normalized_content", flat=True
            )
        )

    def _normalize(self, content: str) -> str:
        return " ".join(content.strip().lower().split())

    def _is_useful(self, content: str) -> bool:
        return len(content.split()) >= 4 and not self._looks_sensitive(content.lower())

    def _looks_sensitive(self, content: str) -> bool:
        sensitive_markers = [
            "api key",
            "password",
            "private key",
            "secret",
            "access token",
            "refresh token",
            "credit card",
        ]
        return any(marker in content for marker in sensitive_markers)
