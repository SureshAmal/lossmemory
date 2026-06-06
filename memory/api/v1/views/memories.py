from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema
from rest_framework import status, viewsets

from memory.api.v1.serializers.memories import (
    CreateMemorySerializer,
    DeleteMemorySerializer,
    MemoryListQuerySerializer,
    UpdateMemorySerializer,
)
from memory.factories import ResponseFactory, TraceFactory
from memory.models import MemoryItem
from memory.repositories import MemoryRepository, ProjectRepository
from memory.services import EmbeddingService, MemoryWriteService


class MemoryViewSet(viewsets.ViewSet):
    repository = MemoryRepository()
    lookup_value_regex = "[0-9a-f-]{36}"

    @extend_schema(
        operation_id="memory_list",
        parameters=[
            OpenApiParameter("project", str, required=True),
            OpenApiParameter("session", str, required=False),
            OpenApiParameter("scope", str, required=False),
            OpenApiParameter("type", str, required=False),
            OpenApiParameter("limit", int, required=False),
            OpenApiParameter("include_meta", bool, required=False),
        ],
        responses=OpenApiTypes.OBJECT,
    )
    def list(self, request):
        serializer = MemoryListQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        payload = serializer.validated_data
        project = ProjectRepository().get_or_create_project(payload["project"])
        items = self.repository.list_for_project(
            project=project,
            session_id=payload.get("session"),
            scope=payload.get("scope"),
            type_=payload.get("type"),
            limit=payload["limit"],
        )
        data = {
            "items": [self._serialize_memory(memory) for memory in items],
            "pagination": {
                "limit": payload["limit"],
                "next_cursor": None,
                "has_more": False,
            },
        }
        meta = TraceFactory.ids() if payload.get("include_meta") else None
        return ResponseFactory.success(data, meta=meta)

    @extend_schema(
        operation_id="memory_create",
        request=CreateMemorySerializer,
        responses=OpenApiTypes.OBJECT,
    )
    def create(self, request):
        serializer = CreateMemorySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = MemoryWriteService().create_memory(serializer.validated_data)
        meta = (
            TraceFactory.ids(serializer.validated_data.get("request_id"))
            if serializer.validated_data.get("include_meta")
            else None
        )
        return ResponseFactory.success(data, meta=meta, status=status.HTTP_201_CREATED)

    @extend_schema(operation_id="memory_read", responses=OpenApiTypes.OBJECT)
    def retrieve(self, request, pk=None):
        memory = get_object_or_404(MemoryItem, pk=pk, deleted_at__isnull=True)
        return ResponseFactory.success(
            {"memory": self._serialize_memory(memory, detailed=True)}
        )

    @extend_schema(
        operation_id="memory_update",
        request=UpdateMemorySerializer,
        responses=OpenApiTypes.OBJECT,
    )
    def partial_update(self, request, pk=None):
        memory = get_object_or_404(MemoryItem, pk=pk, deleted_at__isnull=True)
        serializer = UpdateMemorySerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        payload = serializer.validated_data
        update_fields = ["updated_at"]
        for field in ["content", "importance_score", "confidence_score", "metadata"]:
            if field in payload:
                setattr(memory, field, payload[field])
                update_fields.append(field)
        if payload.get("content"):
            memory.normalized_content = payload["content"].strip().lower()
            update_fields.append("normalized_content")
        if payload.get("reembed") and payload.get("content"):
            memory.embedding = EmbeddingService().embed_document(payload["content"])
            memory.embedding_model = None
            update_fields.extend(["embedding", "embedding_model"])
        memory.save(update_fields=update_fields)
        meta = TraceFactory.ids() if payload.get("include_meta") else None
        return ResponseFactory.success(
            {"memory": self._serialize_memory(memory, detailed=True)}, meta=meta
        )

    @extend_schema(
        operation_id="memory_delete",
        request=DeleteMemorySerializer,
        responses=OpenApiTypes.OBJECT,
    )
    def destroy(self, request, pk=None):
        memory = get_object_or_404(MemoryItem, pk=pk, deleted_at__isnull=True)
        serializer = DeleteMemorySerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        self.repository.soft_delete(
            memory, reason=serializer.validated_data.get("reason")
        )
        data = {
            "id": str(memory.id),
            "deleted": True,
            "deleted_at": timezone.now().isoformat(),
        }
        meta = (
            TraceFactory.ids()
            if serializer.validated_data.get("include_meta")
            else None
        )
        return ResponseFactory.success(data, meta=meta)

    def _serialize_memory(self, memory: MemoryItem, *, detailed: bool = False) -> dict:
        data = {
            "id": str(memory.id),
            "type": memory.type,
            "scope": memory.scope,
            "content": memory.content,
            "importance_score": float(memory.importance_score),
            "confidence_score": float(memory.confidence_score),
            "created_at": memory.created_at.isoformat(),
        }
        if detailed:
            data.update(
                {
                    "project": memory.project.name,
                    "session": memory.session.id if memory.session else None,
                    "metadata": memory.metadata,
                    "updated_at": memory.updated_at.isoformat(),
                }
            )
        return data
