from rest_framework import serializers

from memory.domain.enums import MemoryScope, MemoryType


class CreateMemorySerializer(serializers.Serializer):
    project = serializers.SlugField()
    session = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    user_id = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    scope = serializers.ChoiceField(choices=MemoryScope.values, required=False)
    type = serializers.ChoiceField(choices=MemoryType.values, default=MemoryType.SEMANTIC)
    content = serializers.CharField()
    importance_score = serializers.FloatField(min_value=0.0, max_value=1.0, default=0.5)
    confidence_score = serializers.FloatField(min_value=0.0, max_value=1.0, default=0.8)
    embed = serializers.BooleanField(default=True)
    include_meta = serializers.BooleanField(default=False, required=False)
    request_id = serializers.CharField(required=False, allow_blank=True)
    metadata = serializers.DictField(required=False, default=dict)


class MemoryListQuerySerializer(serializers.Serializer):
    project = serializers.SlugField()
    session = serializers.CharField(required=False, allow_blank=True)
    scope = serializers.ChoiceField(choices=MemoryScope.values, required=False)
    type = serializers.ChoiceField(choices=MemoryType.values, required=False)
    limit = serializers.IntegerField(min_value=1, max_value=100, default=20)
    include_meta = serializers.BooleanField(default=False, required=False)


class UpdateMemorySerializer(serializers.Serializer):
    content = serializers.CharField(required=False)
    importance_score = serializers.FloatField(min_value=0.0, max_value=1.0, required=False)
    confidence_score = serializers.FloatField(min_value=0.0, max_value=1.0, required=False)
    reembed = serializers.BooleanField(default=False, required=False)
    include_meta = serializers.BooleanField(default=False, required=False)
    metadata = serializers.DictField(required=False)


class DeleteMemorySerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True)
    include_meta = serializers.BooleanField(default=False, required=False)
