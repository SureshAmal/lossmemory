import uuid


class TraceFactory:
    """Creates trace metadata without binding callers to one tracing vendor."""

    @staticmethod
    def ids(request_id: str | None = None) -> dict[str, object]:
        return {
            "request_id": request_id or f"req_{uuid.uuid4().hex}",
            "trace_id": f"trace_{uuid.uuid4().hex}",
        }
