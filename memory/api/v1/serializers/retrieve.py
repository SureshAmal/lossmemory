from rest_framework import serializers

from memory.domain.enums import MemoryType


class RetrieveMemorySerializer(serializers.Serializer):
    query = serializers.CharField()
    project = serializers.SlugField()
    session = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    user_id = serializers.CharField(required=False, allow_null=True, allow_blank=True)
    include_project_memory = serializers.BooleanField(default=False, required=False)
    include_user_memory = serializers.BooleanField(default=False, required=False)
    types = serializers.ListField(
        child=serializers.ChoiceField(choices=MemoryType.values),
        required=False,
        allow_empty=True,
    )
    limit = serializers.IntegerField(
        min_value=1, max_value=50, default=8, required=False
    )
    min_score = serializers.FloatField(
        min_value=0.0, max_value=1.0, default=0.65, required=False
    )
    return_context = serializers.BooleanField(default=True, required=False)
    context_format = serializers.ChoiceField(
        choices=["bullet", "markdown", "json", "xml"],
        default="bullet",
        required=False,
    )
    include_raw = serializers.BooleanField(default=True, required=False)
    include_meta = serializers.BooleanField(default=False, required=False)
    request_id = serializers.CharField(required=False, allow_blank=True)
    metadata = serializers.DictField(required=False, default=dict)
