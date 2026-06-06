import time
from contextlib import contextmanager
from typing import Any, Iterator

from django.conf import settings

from memory.factories import TraceFactory
from memory.models import Project, Session
from memory.repositories import TraceRepository


class TracingService:
    """Traces memory operations to Langfuse when configured and always supports DB records."""

    def __init__(self, *, traces: TraceRepository | None = None) -> None:
        self.traces = traces or TraceRepository()
        self._client: Any | None = None

    @contextmanager
    def trace(
        self,
        *,
        operation: str,
        request_id: str | None = None,
        input: dict | None = None,
        metadata: dict | None = None,
    ) -> Iterator[dict[str, object]]:
        started = time.perf_counter()
        trace = TraceFactory.ids(request_id)
        trace["operation"] = operation
        trace["metadata"] = metadata or {}
        trace["_started_at"] = started
        observation = self._start_observation(
            operation=operation,
            input=input,
            metadata={"request_id": trace["request_id"], **(metadata or {})},
        )
        try:
            with observation:
                yield trace
                self._update_current_observation(output=trace)
        finally:
            trace["latency_ms"] = int((time.perf_counter() - started) * 1000)

    def persist(
        self,
        *,
        trace: dict[str, object],
        project: Project,
        session: Session | None,
        usage: dict | None = None,
        model_usage: dict | None = None,
        retrieval: dict | None = None,
        cost: dict | None = None,
        metadata: dict | None = None,
    ) -> None:
        self.traces.create(
            request_id=str(trace["request_id"]),
            trace_id=str(trace["trace_id"]),
            project=project,
            session=session,
            operation=str(trace["operation"]),
            latency_ms=self._latency_ms(trace),
            usage=usage,
            model_usage=model_usage,
            retrieval=retrieval,
            cost=cost,
            metadata=metadata or self._metadata_from_trace(trace),
        )

    def _latency_ms(self, trace: dict[str, object]) -> int:
        if "latency_ms" in trace:
            latency = trace["latency_ms"]
            return int(latency) if isinstance(latency, int | float | str) else 0
        started = trace.get("_started_at")
        if isinstance(started, float):
            return int((time.perf_counter() - started) * 1000)
        return 0

    def _metadata_from_trace(self, trace: dict[str, object]) -> dict:
        metadata = trace.get("metadata", {})
        return metadata if isinstance(metadata, dict) else {}

    @contextmanager
    def _start_observation(
        self,
        *,
        operation: str,
        input: dict | None,
        metadata: dict,
    ) -> Iterator[None]:
        client = self._langfuse_client()
        if client is None:
            yield None
            return
        with client.start_as_current_observation(
            name=operation,
            as_type="span",
            input=input,
            metadata=metadata,
        ):
            yield None

    def _update_current_observation(self, *, output: dict[str, object]) -> None:
        client = self._langfuse_client()
        if client is None:
            return
        try:
            client.update_current_span(output=output)
            client.flush()
        except Exception:
            return

    def _langfuse_client(self):
        if self._client is not None:
            return self._client
        if not settings.LANGFUSE_PUBLIC_KEY or not settings.LANGFUSE_SECRET_KEY:
            return None
        try:
            from langfuse import Langfuse

            self._client = Langfuse(
                public_key=settings.LANGFUSE_PUBLIC_KEY,
                secret_key=settings.LANGFUSE_SECRET_KEY,
                host=settings.LANGFUSE_HOST or None,
                environment=settings.LANGFUSE_ENVIRONMENT,
            )
            return self._client
        except Exception:
            return None
