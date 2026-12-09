from collections.abc import Awaitable, Callable

from agentscope.middleware import MiddlewareBase, TracingMiddleware
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased

from app.config import Settings

TracingMiddlewareFactory = Callable[
    [str, str, str],
    Awaitable[list[MiddlewareBase]],
]

_provider: TracerProvider | None = None


class ConsoleSpanProcessor(BatchSpanProcessor):
    """Queue AgentScope spans and incoming FastAPI HTTP requests for export."""

    def on_end(self, span: ReadableSpan) -> None:
        scope = span.instrumentation_scope
        if scope is None:
            return
        if scope.name == "agentscope" or (
            scope.name == "fastapi"
            and span.kind == trace.SpanKind.SERVER
            and "http.request.method" in (span.attributes or {})
        ):
            super().on_end(span)


def _exporter_headers(settings: Settings) -> dict[str, str] | None:
    """Build the optional Aliyun ARMS headers without empty values."""
    headers = {
        "x-arms-license-key": settings.otel_arms_license_key,
        "x-arms-project": settings.otel_arms_project,
        "x-cms-workspace": settings.otel_cms_workspace,
    }
    return {key: value for key, value in headers.items() if value} or None


def setup_tracing(settings: Settings) -> TracerProvider | None:
    """Install the process-wide tracer provider when tracing is enabled.

    Returns the provider only when this call created it, so the caller can
    own its shutdown. A second application in the same process reuses the
    provider instead of trying to replace the OpenTelemetry global.
    """
    global _provider
    if not settings.otel_enabled or _provider is not None:
        return None
    if isinstance(trace.get_tracer_provider(), TracerProvider):
        return None

    provider = TracerProvider(
        resource=Resource.create({"service.name": settings.otel_service_name}),
        sampler=ParentBased(TraceIdRatioBased(settings.otel_sample_ratio)),
    )
    exporter = OTLPSpanExporter(
        endpoint=settings.otel_endpoint,
        headers=_exporter_headers(settings),
    )
    provider.add_span_processor(ConsoleSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    _provider = provider
    return provider


def shutdown_tracing(provider: TracerProvider | None) -> None:
    """Flush queued spans and stop the provider created by setup_tracing."""
    if provider is None:
        return
    provider.force_flush(timeout_millis=5000)
    provider.shutdown()


def agent_tracing_middlewares(
    settings: Settings,
) -> TracingMiddlewareFactory | None:
    """Return the AgentScope middleware factory only when tracing is on."""
    if not settings.otel_enabled:
        return None

    async def factory(
        _user_id: str,
        _agent_id: str,
        _session_id: str,
    ) -> list[MiddlewareBase]:
        return [TracingMiddleware()]

    return factory
