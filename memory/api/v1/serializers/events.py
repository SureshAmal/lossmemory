from rest_framework import serializers

from memory.domain.enums import EventRole, EventSource, MemoryScope, MemoryType


class EventMessageSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=EventRole.values)
    content = serializers.CharField()


class MemoryWriteOptionsSerializer(serializers.Serializer):
    mode = serializers.ChoiceField(choices=["none", "sync", "background"], default="background")
    extract = serializers.BooleanField(default=True)
    target_scope = serializers.ChoiceField(choices=MemoryScope.values, default=MemoryScope.SESSION)
    allowed_types = serializers.ListField(  # type: ignore[assignment]
        child=serializers.ChoiceField(choices=MemoryType.values),
        required=False,
    )


class StoreEventsSerializer(serializers.Serializer):
    project = serializers.SlugField()
    session = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    user_id = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    source = serializers.ChoiceField(choices=EventSource.values)  # type: ignore[assignment]
    messages = EventMessageSerializer(many=True)
    memory_write = MemoryWriteOptionsSerializer(required=False, default=dict)
    include_meta = serializers.BooleanField(default=False, required=False)
    request_id = serializers.CharField(required=False, allow_blank=True)
    metadata = serializers.DictField(required=False, default=dict)
