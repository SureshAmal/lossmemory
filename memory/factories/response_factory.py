from rest_framework.response import Response


class ResponseFactory:
    """Builds consistent API envelopes for successful and failed responses."""

    @staticmethod
    def success(data: dict, *, meta: dict | None = None, status: int = 200) -> Response:
        payload = {"success": True, "data": data}
        if meta is not None:
            payload["meta"] = meta
        return Response(payload, status=status)

    @staticmethod
    def error(
        *,
        code: str,
        message: str,
        details: list[dict] | None = None,
        meta: dict | None = None,
        status: int = 400,
    ) -> Response:
        payload = {
            "success": False,
            "error": {
                "code": code,
                "message": message,
                "details": details or [],
            },
        }
        if meta is not None:
            payload["meta"] = meta
        return Response(payload, status=status)
