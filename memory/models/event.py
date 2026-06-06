import uuid

from django.db import models

from memory.domain.enums import EventRole, EventSource

from .project import Project
from .session import Session


class MemoryEvent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="events"
    )
    session = models.ForeignKey(
        Session,
        on_delete=models.SET_NULL,
        related_name="events",
        blank=True,
        null=True,
    )
    user_id = models.CharField(max_length=160, blank=True, null=True)
    source = models.CharField(max_length=32, choices=EventSource.choices)
    role = models.CharField(max_length=32, choices=EventRole.choices)
    content = models.TextField()
    token_count = models.PositiveIntegerField(default=0)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["project", "session", "created_at"]),
            models.Index(fields=["source", "role"]),
        ]
        ordering = ["created_at"]
