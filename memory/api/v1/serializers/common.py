from rest_framework import serializers


class IncludeMetaSerializer(serializers.Serializer):
    include_meta = serializers.BooleanField(default=False, required=False)
    request_id = serializers.CharField(required=False, allow_blank=True)
    metadata = serializers.DictField(required=False, default=dict)
