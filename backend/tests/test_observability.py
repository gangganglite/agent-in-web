import asyncio
from pathlib import Path

import pytest
from agentscope.middleware import TracingMiddleware
from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import SpanKind
from pydantic import ValidationError

import app.core.factory as factory_module
import app.observability as observability
from app.config import Settings
from app.observability import (
    ConsoleSpanProcessor,
    agent_tracing_middlewares,
    setup_tracing,
    shutdown_tracing,
)
from main import build_app


def test_tracing_disabled_by_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(observability, "_provider", None)
    settings = Settings(_env_file=None, data_dir=tmp_path / "data")

    assert settings.otel_enabled is False
    assert setup_tracing(settings) is None


def test_tracing_middleware_factory_only_when_enabled(tmp_path: Path) -> None:
    disabled = Settings(_env_file=None, data_dir=tmp_path / "disabled")
    assert agent_tracing_middlewares(disabled) is None

    enabled = Settings(_env_file=None, data_dir=tmp_path / "enabled", otel_enabled=True)
    factory = agent_tracing_middlewares(enabled)
    assert factory is not None

    middlewares = asyncio.run(factory("user", "agent", "session"))
    assert len(middlewares) == 1
    assert isinstance(middlewares[0], TracingMiddleware)


def test_setup_tracing_installs_provider_and_exporter(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeExporter:
        def __init__(
            self,
            endpoint: str | None = None,
            headers: dict[str, str] | None = None,
        ) -> None:
            self.endpoint = endpoint
            self.headers = headers

    class FakeProcessor:
        def __init__(self, exporter: FakeExporter) -> None:
            self.exporter = exporter

    class FakeProvider:
        def __init__(self, *, resource: object, sampler: object) -> None:
            self.resource = resource
            self.sampler = sampler
            self.processors: list[FakeProcessor] = []
            self.flush_timeouts: list[int] = []
            self.shutdown_called = False

        def add_span_processor(self, processor: FakeProcessor) -> None:
            self.processors.append(processor)

        def force_flush(self, timeout_millis: int) -> bool:
            self.flush_timeouts.append(timeout_millis)
            return True

        def shutdown(self) -> None:
            self.shutdown_called = True

    installed: list[FakeProvider] = []
    monkeypatch.setattr(observability, "_provider", None)
    monkeypatch.setattr(observability, "TracerProvider", FakeProvider)
    monkeypatch.setattr(observability, "ConsoleSpanProcessor", FakeProcessor)
    monkeypatch.setattr(observability, "OTLPSpanExporter", FakeExporter)
    monkeypatch.setattr(observability.trace, "get_tracer_provider", lambda: object())
    monkeypatch.setattr(observability.trace, "set_tracer_provider", installed.append)

    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        otel_enabled=True,
        otel_service_name="aiw-test",
        otel_endpoint="http://127.0.0.1:4318/v1/traces",
        otel_sample_ratio=0.5,
        otel_arms_license_key="test-license-key",
        otel_arms_project="test-project",
        otel_cms_workspace="test-workspace",
    )
    provider = setup_tracing(settings)

    assert isinstance(provider, FakeProvider)
    assert installed == [provider]
    assert provider.resource.attributes["service.name"] == "aiw-test"
    assert provider.processors[0].exporter.endpoint == settings.otel_endpoint
    assert provider.processors[0].exporter.headers == {
        "x-arms-license-key": "test-license-key",
        "x-arms-project": "test-project",
        "x-cms-workspace": "test-workspace",
    }
    assert provider.sampler is not None

    shutdown_tracing(provider)
    assert provider.flush_timeouts == [5000]
    assert provider.shutdown_called is True


def test_setup_tracing_uses_environment_exporter_when_endpoint_is_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeExporter:
        def __init__(
            self,
            endpoint: str | None = None,
            headers: dict[str, str] | None = None,
        ) -> None:
            self.endpoint = endpoint
            self.headers = headers

    class FakeProvider:
        def __init__(self, *, resource: object, sampler: object) -> None:
            del resource, sampler
            self.processors: list[object] = []

        def add_span_processor(self, processor: object) -> None:
            self.processors.append(processor)

    monkeypatch.setattr(observability, "_provider", None)
    monkeypatch.setattr(observability, "TracerProvider", FakeProvider)
    monkeypatch.setattr(observability, "ConsoleSpanProcessor", lambda exporter: exporter)
    monkeypatch.setattr(observability, "OTLPSpanExporter", FakeExporter)
    monkeypatch.setattr(observability.trace, "get_tracer_provider", lambda: object())
    monkeypatch.setattr(observability.trace, "set_tracer_provider", lambda provider: None)

    settings = Settings(_env_file=None, data_dir=tmp_path / "data", otel_enabled=True)
    provider = setup_tracing(settings)

    assert isinstance(provider, FakeProvider)
    assert isinstance(provider.processors[0], FakeExporter)
    assert provider.processors[0].headers is None


def test_processor_exports_only_agentscope_and_fastapi_http_requests() -> None:
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(ConsoleSpanProcessor(exporter))
    try:
        fastapi = provider.get_tracer("fastapi")
        http_attributes = {"http.request.method": "POST"}
        fastapi.start_span("request", kind=SpanKind.SERVER, attributes=http_attributes).end()
        fastapi.start_span("serialization", attributes=http_attributes).end()
        fastapi.start_span("websocket", kind=SpanKind.SERVER).end()
        provider.get_tracer("mcp-python-sdk").start_span("tools/call").end()
        provider.get_tracer("agentscope").start_span("execute_tool").end()

        assert provider.force_flush()
        assert [span.name for span in exporter.get_finished_spans()] == ["request", "execute_tool"]
    finally:
        provider.shutdown()


def test_sample_ratio_is_validated(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, data_dir=tmp_path / "data", otel_sample_ratio=1.5)


def test_build_core_app_passes_tracing_factory_to_create_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_create_app(**kwargs: object) -> FastAPI:
        captured.update(kwargs)
        return FastAPI()

    monkeypatch.setattr(
        factory_module,
        "AsyncSQLAlchemyStorage",
        lambda *args, **kwargs: object(),
    )
    monkeypatch.setattr(factory_module, "create_app", fake_create_app)

    factory_module.build_core_app(
        Settings(_env_file=None, data_dir=tmp_path / "enabled", otel_enabled=True),
        object(),
    )
    factory = captured["extra_agent_middlewares"]
    assert callable(factory)
    middlewares = asyncio.run(factory("user", "agent", "session"))
    assert isinstance(middlewares[0], TracingMiddleware)

    factory_module.build_core_app(
        Settings(_env_file=None, data_dir=tmp_path / "disabled", otel_enabled=False),
        object(),
    )
    assert captured["extra_agent_middlewares"] is None


def test_lifespan_sets_up_and_shuts_down_tracing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = object()
    calls: list[object] = []

    def fake_setup(settings: Settings) -> object:
        del settings
        calls.append("setup")
        return provider

    monkeypatch.setattr("main.setup_tracing", fake_setup)
    monkeypatch.setattr("main.shutdown_tracing", lambda value: calls.append(("shutdown", value)))

    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        frontend_dist=tmp_path / "missing-dist",
    )
    with TestClient(build_app(settings)) as client:
        assert client.get("/api/health").status_code == 200

    assert calls == ["setup", ("shutdown", provider)]
