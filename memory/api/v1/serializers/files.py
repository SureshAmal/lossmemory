import json

from rest_framework import serializers

from memory.domain.enums import MemoryScope


class FilePayloadSerializer(serializers.Serializer):
    project = serializers.SlugField()
    session = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    user_id = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    scope = serializers.ChoiceField(choices=MemoryScope.values, default=MemoryScope.TEMPORARY)
    store_file = serializers.BooleanField(default=True)
    extract_memories = serializers.BooleanField(default=False)
    chunking = serializers.DictField(required=False, default=dict)
    include_meta = serializers.BooleanField(default=False, required=False)
    metadata = serializers.DictField(required=False, default=dict)


class FileIngestSerializer(serializers.Serializer):
    payload = serializers.CharField()

    def validate_payload(self, value: str) -> dict:
        try:
            payload = json.loads(value)
        except json.JSONDecodeError as exc:
            raise serializers.ValidationError("payload must be valid JSON") from exc
        serializer = FilePayloadSerializer(data=payload)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data
