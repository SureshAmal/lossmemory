from __future__ import annotations

from django.db import connection
from django.db.models import Q, QuerySet
from django.utils import timezone

from memory.domain.enums import MemoryScope
from memory.models import MemoryItem, Project, Session


class MemoryRepository:
    """Query and mutation boundary for memory_items."""

    def base_queryset(self) -> QuerySet[MemoryItem]:
        return MemoryItem.objects.select_related(
            "project", "session", "source_event"
        ).filter(
            deleted_at__isnull=True,
            superseded_by__isnull=True,
        )

    def create(self, **kwargs) -> MemoryItem:
        return MemoryItem.objects.create(**kwargs)

    def list_for_project(
        self,
        *,
        project: Project,
        session_id: str | None = None,
        scope: str | None = None,
        type_: str | None = None,
        limit: int = 20,
    ) -> QuerySet[MemoryItem]:
        queryset = self.base_queryset().filter(project=project)
        if session_id:
            queryset = queryset.filter(session_id=session_id)
        if scope:
            queryset = queryset.filter(scope=scope)
        if type_:
            queryset = queryset.filter(type=type_)
        return queryset[:limit]

    def soft_delete(
        self, memory: MemoryItem, *, reason: str | None = None
    ) -> MemoryItem:
        memory.deleted_at = timezone.now()
        metadata = dict(memory.metadata)
        if reason:
            metadata["delete_reason"] = reason
        memory.metadata = metadata
        memory.save(update_fields=["deleted_at", "metadata", "updated_at"])
        return memory

    def retrieve(
        self,
        *,
        project: Project,
        session: Session | None,
        query: str,
        query_embedding: list[float] | None,
        include_project_memory: bool,
        include_user_memory: bool,
        user_id: str | None,
        types: list[str] | None,
        limit: int,
        min_score: float,
    ) -> list[tuple[MemoryItem, float]]:
        queryset = self.base_queryset().filter(project=project)
        queryset = self._apply_scope_filters(
            queryset=queryset,
            session=session,
            include_project_memory=include_project_memory,
            include_user_memory=include_user_memory,
            user_id=user_id,
        )
        if types:
            queryset = queryset.filter(type__in=types)

        if connection.vendor == "postgresql" and query_embedding:
            vector_results = self._postgres_vector_search(
                queryset=queryset,
                query_embedding=query_embedding,
                limit=limit,
                min_score=min_score,
            )
            if vector_results:
                return vector_results

        return self._sqlite_text_fallback(queryset=queryset, query=query, limit=limit)

    def _apply_scope_filters(
        self,
        *,
        queryset: QuerySet[MemoryItem],
        session: Session | None,
        include_project_memory: bool,
        include_user_memory: bool,
        user_id: str | None,
    ) -> QuerySet[MemoryItem]:
        if session and not include_project_memory:
            scope_filter = Q(scope=MemoryScope.SESSION, session=session)
        elif session and include_project_memory:
            scope_filter = Q(scope=MemoryScope.SESSION, session=session) | Q(
                scope=MemoryScope.PROJECT
            )
        else:
            scope_filter = Q(scope=MemoryScope.PROJECT)

        if include_user_memory and user_id:
            scope_filter |= Q(scope=MemoryScope.USER, user_id=user_id)

        return queryset.filter(scope_filter)

    def _postgres_vector_search(
        self,
        *,
        queryset: QuerySet[MemoryItem],
        query_embedding: list[float],
        limit: int,
        min_score: float,
    ) -> list[tuple[MemoryItem, float]]:
        ids = list(queryset.values_list("id", flat=True))
        if not ids:
            return []

        sql = """
            SELECT id, 1 - (embedding <=> %s::vector) AS similarity
            FROM memory_memoryitem
            WHERE id = ANY(%s)
              AND embedding IS NOT NULL
              AND 1 - (embedding <=> %s::vector) >= %s
            ORDER BY embedding <=> %s::vector
            LIMIT %s
        """
        vector_literal = "[" + ",".join(str(value) for value in query_embedding) + "]"
        with connection.cursor() as cursor:
            cursor.execute(
                sql,
                [vector_literal, ids, vector_literal, min_score, vector_literal, limit],
            )
            scored_ids = cursor.fetchall()

        memory_by_id = {
            memory.id: memory
            for memory in queryset.filter(id__in=[row[0] for row in scored_ids])
        }
        return [
            (memory_by_id[memory_id], float(score)) for memory_id, score in scored_ids
        ]

    def _sqlite_text_fallback(
        self,
        *,
        queryset: QuerySet[MemoryItem],
        query: str,
        limit: int,
    ) -> list[tuple[MemoryItem, float]]:
        terms = [term.lower() for term in query.split() if len(term) > 2]
        memories = list(queryset[: max(limit * 5, limit)])
        scored: list[tuple[MemoryItem, float]] = []
        for memory in memories:
            content = memory.content.lower()
            overlap = sum(1 for term in terms if term in content)
            score = 1.0 if not terms else overlap / len(terms)
            if score > 0:
                scored.append((memory, score))
        return sorted(scored, key=lambda item: item[1], reverse=True)[:limit]
