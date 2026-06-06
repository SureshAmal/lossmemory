from memory.models import Project, Session, TraceRecord


class TraceRepository:
    """Persists local trace records independent of the external tracing provider."""

    def create(
        self,
        *,
        request_id: str,
        trace_id: str,
        project: Project,
        session: Session | None,
        operation: str,
        latency_ms: int,
        usage: dict | None = None,
        model_usage: dict | None = None,
        retrieval: dict | None = None,
        cost: dict | None = None,
        metadata: dict | None = None,
    ) -> TraceRecord:
        return TraceRecord.objects.create(
            request_id=request_id,
            trace_id=trace_id,
            project=project,
            session=session,
            operation=operation,
            latency_ms=latency_ms,
            usage=usage or {},
            model_usage=model_usage or {},
            retrieval=retrieval or {},
            cost=cost or {},
            metadata=metadata or {},
        )
