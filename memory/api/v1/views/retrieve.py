from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework.views import APIView

from memory.api.v1.serializers.retrieve import RetrieveMemorySerializer
from memory.factories import ResponseFactory
from memory.services import RetrievalService


class RetrieveMemoryView(APIView):
    @extend_schema(
        operation_id="memory_retrieve",
        request=RetrieveMemorySerializer,
        responses=OpenApiTypes.OBJECT,
    )
    def post(self, request):
        serializer = RetrieveMemorySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = RetrievalService().retrieve(serializer.validated_data)
        return ResponseFactory.success(result["data"], meta=result["meta"])
