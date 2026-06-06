import uuid

from django.conf import settings
from django.db import models
from pgvector.django import HnswIndex, VectorField

from memory.domain.enums import MemoryScope

from .project import Project
from .session import Session


class FileSource(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="files")
    session = models.ForeignKey(
        Session,
        on_delete=models.SET_NULL,
        related_name="files",
        blank=True,
        null=True,
    )
    user_id = models.CharField(max_length=160, blank=True, null=True)
    scope = models.CharField(max_length=32, choices=MemoryScope.choices)
    file_name = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=120, blank=True, null=True)
    checksum = models.CharField(max_length=160)
    storage_path = models.TextField(blank=True, null=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["project", "session"]),
            models.Index(fields=["checksum"]),
        ]
        ordering = ["-created_at"]


class FileChunk(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    file = models.ForeignKey(
        FileSource, on_delete=models.CASCADE, related_name="chunks"
    )
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="file_chunks"
    )
    session = models.ForeignKey(
        Session,
        on_delete=models.SET_NULL,
        related_name="file_chunks",
        blank=True,
        null=True,
    )
    chunk_index = models.PositiveIntegerField()
    content = models.TextField()
    embedding = VectorField(
        dimensions=settings.MEMORY_EMBEDDING_DIMENSIONS,
        blank=True,
        null=True,
    )
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["project", "session", "chunk_index"]),
            HnswIndex(
                name="file_chunk_embedding_hnsw_idx",
                fields=["embedding"],
                m=16,
                ef_construction=64,
                opclasses=["vector_cosine_ops"],
            ),
        ]
        ordering = ["chunk_index"]
