from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import status
from rest_framework.views import APIView

from memory.api.v1.serializers.events import StoreEventsSerializer
from memory.factories import ResponseFactory
from memory.services import MemoryWriteService


class StoreEventsView(APIView):
    @extend_schema(
        operation_id="memory_events_create",
        request=StoreEventsSerializer,
        responses=OpenApiTypes.OBJECT,
    )
    def post(self, request):
        serializer = StoreEventsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = MemoryWriteService().store_events(serializer.validated_data)
        return ResponseFactory.success(
            result["data"],
            meta=result["meta"],
            status=status.HTTP_201_CREATED,
        )
