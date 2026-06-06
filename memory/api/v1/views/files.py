from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import status
from rest_framework.views import APIView

from memory.api.v1.serializers.files import FileIngestSerializer
from memory.factories import ResponseFactory
from memory.services.file_ingestion_service import FileIngestionService


class FileIngestView(APIView):
    @extend_schema(
        operation_id="memory_files_create",
        request=FileIngestSerializer,
        responses=OpenApiTypes.OBJECT,
    )
    def post(self, request):
        serializer = FileIngestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        files = request.FILES.getlist("files") or request.FILES.getlist("files[]")
        result = FileIngestionService().ingest(
            payload=serializer.validated_data["payload"],
            files=files,
        )
        return ResponseFactory.success(
            result["data"],
            meta=result["meta"],
            status=status.HTTP_201_CREATED,
        )
