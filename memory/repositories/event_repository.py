from memory.models import MemoryEvent, Project, Session


class EventRepository:
    """Persists raw conversation, tool, system, and file events."""

    def create_many(
        self,
        *,
        project: Project,
        session: Session | None,
        user_id: str | None,
        source: str,
        messages: list[dict],
        metadata: dict | None = None,
    ) -> list[MemoryEvent]:
        events = [
            MemoryEvent(
                project=project,
                session=session,
                user_id=user_id,
                source=source,
                role=message["role"],
                content=message["content"],
                metadata=metadata or {},
            )
            for message in messages
        ]
        return list(MemoryEvent.objects.bulk_create(events))

    def list_by_ids(self, event_ids: list[str]) -> list[MemoryEvent]:
        return list(
            MemoryEvent.objects.select_related("project", "session")
            .filter(id__in=event_ids)
            .order_by("created_at")
        )
