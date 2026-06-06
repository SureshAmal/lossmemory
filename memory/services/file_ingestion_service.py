import hashlib
import re
from pathlib import Path

from django.conf import settings

from memory.models import FileChunk, FileSource
from memory.repositories import ProjectRepository
from memory.services.embedding_service import EmbeddingService
from memory.services.extraction_service import MemoryExtractionService
from memory.services.tracing_service import TracingService


class FileIngestionService:
    """Stores uploaded files, creates embedded chunks, and optionally extracts memories."""

    def __init__(
        self,
        *,
        projects: ProjectRepository | None = None,
        embeddings: EmbeddingService | None = None,
        extraction: MemoryExtractionService | None = None,
        tracing: TracingService | None = None,
    ) -> None:
        self.projects = projects or ProjectRepository()
        self.embeddings = embeddings or EmbeddingService()
        self.extraction = extraction or MemoryExtractionService(embeddings=self.embeddings)
        self.tracing = tracing or TracingService()

    def ingest(self, *, payload: dict, files: list) -> dict:
        with self.tracing.trace(
            operation="memory.file_ingest",
            request_id=payload.get("request_id"),
            input={"project": payload["project"], "file_count": len(files)},
            metadata=payload.get("metadata"),
        ) as trace:
            project = self.projects.get_or_create_project(payload["project"])
            session = self.projects.get_or_create_session(
                project=project,
                session_id=payload.get("session"),
                user_id=payload.get("user_id"),
            )
            stored_files = []
            for uploaded in files:
                stored_files.append(
                    self._ingest_one(
                        payload=payload,
                        uploaded=uploaded,
                        project=project,
                        session=session,
                    )
                )
            usage = {
                "total_tokens": sum(file["embedding_tokens"] for file in stored_files),
                "input_tokens": sum(file["embedding_tokens"] for file in stored_files),
                "output_tokens": 0,
                "embedding_tokens": sum(file["embedding_tokens"] for file in stored_files),
                "estimated": True,
            }
            trace["files_processed"] = len(stored_files)
            trace["chunks_created"] = sum(file["chunks_created"] for file in stored_files)
            self.tracing.persist(
                trace=trace,
                project=project,
                session=session,
                usage=usage,
                model_usage={
                    "embedding_model": settings.MEMORY_EMBEDDING_MODEL,
                    "embedding_dimensions": settings.MEMORY_EMBEDDING_DIMENSIONS,
                },
                metadata=payload.get("metadata"),
            )
            meta = None
            if payload.get("include_meta", False):
                meta = {
                    "request_id": trace["request_id"],
                    "trace_id": trace["trace_id"],
                    "operation": trace["operation"],
                    "usage": usage,
                    "models": {
                        "embedding_model": settings.MEMORY_EMBEDDING_MODEL,
                        "embedding_dimensions": settings.MEMORY_EMBEDDING_DIMENSIONS,
                    },
                }
            return {"data": {"files": stored_files}, "meta": meta}

    def process_file(self, *, file_source: FileSource, extract_memories: bool = False) -> dict:
        if not file_source.storage_path:
            return {
                "id": str(file_source.id),
                "status": "skipped",
                "reason": "file has no storage_path",
                "chunks_created": 0,
                "memories_extracted": 0,
            }
        path = Path(file_source.storage_path)
        if not path.exists():
            return {
                "id": str(file_source.id),
                "status": "skipped",
                "reason": "stored file does not exist",
                "chunks_created": 0,
                "memories_extracted": 0,
            }
        text = path.read_text(encoding="utf-8", errors="replace")
        chunks = self._replace_chunks(
            file_source=file_source,
            text=text,
            chunking=file_source.metadata.get("chunking", {}),
        )
        memories = []
        if extract_memories:
            memories = self.extraction.extract_text_and_store(
                text=text,
                project=file_source.project,
                session=file_source.session,
                user_id=file_source.user_id,
                target_scope=file_source.scope,
                source_file=file_source,
            )
        return {
            "id": str(file_source.id),
            "status": "processed",
            "chunks_created": len(chunks),
            "memories_extracted": len(memories),
            "memory_ids": [str(memory.id) for memory in memories],
        }

    def _ingest_one(self, *, payload: dict, uploaded, project, session) -> dict:
        checksum = self._checksum(uploaded)
        raw_bytes = uploaded.read()
        uploaded.seek(0)
        text = self._extract_text(raw_bytes)
        scope = payload.get("scope") or ("session" if session else "project")
        storage_path = self._store_upload(
            project_name=project.name,
            checksum=checksum,
            file_name=uploaded.name,
            raw_bytes=raw_bytes,
        ) if payload.get("store_file", True) else None
        metadata = {
            **payload.get("metadata", {}),
            "chunking": payload.get("chunking", {}),
            "text_bytes": len(raw_bytes),
        }
        file_source = FileSource.objects.create(
            project=project,
            session=session,
            user_id=payload.get("user_id"),
            scope=scope,
            file_name=uploaded.name,
            mime_type=getattr(uploaded, "content_type", None),
            checksum=f"sha256:{checksum}",
            storage_path=str(storage_path) if storage_path else None,
            metadata=metadata,
        )
        chunks = self._replace_chunks(
            file_source=file_source,
            text=text,
            chunking=payload.get("chunking", {}),
        )
        memories = []
        if payload.get("extract_memories", False):
            memories = self.extraction.extract_text_and_store(
                text=text,
                project=project,
                session=session,
                user_id=payload.get("user_id"),
                target_scope=scope,
                source_file=file_source,
            )
        return {
            "id": str(file_source.id),
            "name": file_source.file_name,
            "mime_type": file_source.mime_type,
            "scope": file_source.scope,
            "status": "processed",
            "checksum": file_source.checksum,
            "stored": storage_path is not None,
            "chunks_created": len(chunks),
            "memories_extracted": len(memories),
            "memory_ids": [str(memory.id) for memory in memories],
            "embedding_tokens": sum(len(chunk.content.split()) for chunk in chunks),
        }

    def _replace_chunks(
        self,
        *,
        file_source: FileSource,
        text: str,
        chunking: dict,
    ) -> list[FileChunk]:
        file_source.chunks.all().delete()
        chunks = self._chunk_text(
            text,
            chunk_size=int(chunking.get("chunk_size", 1000)),
            chunk_overlap=int(chunking.get("chunk_overlap", 150)),
        )
        created = []
        for index, chunk in enumerate(chunks):
            created.append(
                FileChunk(
                    file=file_source,
                    project=file_source.project,
                    session=file_source.session,
                    chunk_index=index,
                    content=chunk,
                    embedding=self.embeddings.embed_document(chunk),
                    metadata={"chunk_size": len(chunk)},
                )
            )
        return list(FileChunk.objects.bulk_create(created))

    def _chunk_text(self, text: str, *, chunk_size: int, chunk_overlap: int) -> list[str]:
        normalized = re.sub(r"\s+", " ", text).strip()
        if not normalized:
            return []
        chunk_size = max(chunk_size, 100)
        chunk_overlap = max(min(chunk_overlap, chunk_size - 1), 0)
        chunks = []
        start = 0
        while start < len(normalized):
            end = min(start + chunk_size, len(normalized))
            chunks.append(normalized[start:end].strip())
            if end == len(normalized):
                break
            start = end - chunk_overlap
        return [chunk for chunk in chunks if chunk]

    def _extract_text(self, raw_bytes: bytes) -> str:
        return raw_bytes.decode("utf-8", errors="replace")

    def _store_upload(
        self,
        *,
        project_name: str,
        checksum: str,
        file_name: str,
        raw_bytes: bytes,
    ) -> Path:
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", file_name).strip("_") or "upload.txt"
        directory = settings.MEMORY_FILE_STORAGE_DIR / project_name
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{checksum[:16]}_{safe_name}"
        path.write_bytes(raw_bytes)
        return path

    def _checksum(self, uploaded) -> str:
        digest = hashlib.sha256()
        for chunk in uploaded.chunks():
            digest.update(chunk)
        uploaded.seek(0)
        return digest.hexdigest()
