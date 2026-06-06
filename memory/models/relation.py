import uuid

from django.db import models

from memory.domain.enums import RelationType

from .memory import MemoryItem
from .project import Project


class MemoryRelation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="memory_relations"
    )
    source_memory = models.ForeignKey(
        MemoryItem,
        on_delete=models.CASCADE,
        related_name="outgoing_relations",
    )
    target_memory = models.ForeignKey(
        MemoryItem,
        on_delete=models.CASCADE,
        related_name="incoming_relations",
    )
    relation_type = models.CharField(max_length=32, choices=RelationType.choices)
    reason = models.TextField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["project", "relation_type"]),
            models.Index(fields=["source_memory", "target_memory"]),
        ]
