import uuid

from django.db import models

from .project import Project
from .session import Session


class TraceRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    request_id = models.CharField(max_length=160, db_index=True)
    trace_id = models.CharField(max_length=160, db_index=True)
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="traces"
    )
    session = models.ForeignKey(
        Session,
        on_delete=models.SET_NULL,
        related_name="traces",
        blank=True,
        null=True,
    )
    operation = models.CharField(max_length=120)
    latency_ms = models.PositiveIntegerField(default=0)
    usage = models.JSONField(default=dict, blank=True)
    model_usage = models.JSONField(default=dict, blank=True)
    retrieval = models.JSONField(default=dict, blank=True)
    cost = models.JSONField(default=dict, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=["project", "operation", "created_at"]),
            models.Index(fields=["request_id", "trace_id"]),
        ]
