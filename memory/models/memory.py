import uuid

from django.conf import settings
from django.db import models
from pgvector.django import HnswIndex, VectorField

from memory.domain.enums import MemoryScope, MemoryType

from .event import MemoryEvent
from .file import FileSource
from .project import Project
from .session import Session


class MemoryItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="memories"
    )
    session = models.ForeignKey(
        Session,
        on_delete=models.SET_NULL,
        related_name="memories",
        blank=True,
        null=True,
    )
    user_id = models.CharField(max_length=160, blank=True, null=True)
    scope = models.CharField(max_length=32, choices=MemoryScope.choices)
    type = models.CharField(max_length=32, choices=MemoryType.choices)
    content = models.TextField()
    normalized_content = models.TextField(blank=True, null=True)
    importance_score = models.DecimalField(max_digits=4, decimal_places=3, default=0.5)
    confidence_score = models.DecimalField(max_digits=4, decimal_places=3, default=0.8)
    source_event = models.ForeignKey(
        MemoryEvent,
        on_delete=models.SET_NULL,
        related_name="memories",
        blank=True,
        null=True,
    )
    source_file = models.ForeignKey(
        FileSource,
        on_delete=models.SET_NULL,
        related_name="memories",
        blank=True,
        null=True,
    )
    embedding = VectorField(
        dimensions=settings.MEMORY_EMBEDDING_DIMENSIONS,
        blank=True,
        null=True,
    )
    embedding_model = models.CharField(max_length=160, blank=True, null=True)
    embedding_dimensions = models.PositiveIntegerField(
        default=settings.MEMORY_EMBEDDING_DIMENSIONS
    )
    metadata = models.JSONField(default=dict, blank=True)
    valid_from = models.DateTimeField(blank=True, null=True)
    valid_until = models.DateTimeField(blank=True, null=True)
    superseded_by = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="superseded_items",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    deleted_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        indexes = [
            models.Index(fields=["project", "session", "type"]),
            models.Index(fields=["project", "scope", "type"]),
            models.Index(fields=["project", "-created_at"]),
            HnswIndex(
                name="memory_embedding_hnsw_idx",
                fields=["embedding"],
                m=16,
                ef_construction=64,
                opclasses=["vector_cosine_ops"],
            ),
        ]
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return self.content[:80]
