from celery import shared_task

from memory.models import FileSource
from memory.repositories import EventRepository
from memory.services import MemoryExtractionService
from memory.services.file_ingestion_service import FileIngestionService


@shared_task
def extract_memories(
    event_ids: list[str],
    *,
    target_scope: str,
    allowed_types: list[str] | None = None,
) -> dict:
    """Extract and persist memories from stored raw events."""

    events = EventRepository().list_by_ids(event_ids)
    if not events:
        return {"status": "skipped", "event_ids": event_ids, "memories_extracted": 0}
    first = events[0]
    stored = MemoryExtractionService().extract_and_store(
        events=events,
        project=first.project,
        session=first.session,
        user_id=first.user_id,
        target_scope=target_scope,
        allowed_types=allowed_types,
    )
    return {
        "status": "completed",
        "event_ids": event_ids,
        "memories_extracted": len(stored),
        "memory_ids": [str(memory.id) for memory in stored],
    }


@shared_task
def embed_file_chunks(file_id: str, *, extract_memories: bool = False) -> dict:
    """Rebuild embedded file chunks for a stored file."""

    try:
        file_source = FileSource.objects.select_related("project", "session").get(id=file_id)
    except FileSource.DoesNotExist:
        return {"status": "skipped", "file_id": file_id, "reason": "file not found"}
    result = FileIngestionService().process_file(
        file_source=file_source,
        extract_memories=extract_memories,
    )
    result["file_id"] = file_id
    return result
