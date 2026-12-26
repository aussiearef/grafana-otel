import json
from dataclasses import dataclass, field

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import InMemoryLogRecordExporter, SimpleLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app import config
from app.main import create_app
from app.telemetry import Telemetry, configure_stdout_logging
from tests import mock_openai


@pytest.fixture(scope="session")
def mock_base_url() -> str:
    return mock_openai.start_in_background()


@dataclass
class Lab:
    client: TestClient
    span_exporter: InMemorySpanExporter
    metric_reader: InMemoryMetricReader
    log_exporter: InMemoryLogRecordExporter
    app: object
    _metrics: dict = field(default_factory=dict)

    def infer(self, scenario: str = "ok", model: str = config.DEFAULT_MODEL, **extra):
        payload = {"api_key": mock_openai.key_for(scenario), "model": model, **extra}
        return self.client.post("/api/inference", json=payload)

    def spans(self) -> dict:
        return {span.name: span for span in self.span_exporter.get_finished_spans()}

    def logs(self) -> list:
        return [item.log_record for item in self.log_exporter.get_finished_logs()]

    def points(self, name: str, **attributes) -> list:
        """Data points of a metric that match the attributes and hold a non-zero value."""
        data = self.metric_reader.get_metrics_data()
        found = []
        for resource in data.resource_metrics if data else []:
            for scope in resource.scope_metrics:
                for metric in scope.metrics:
                    if metric.name == name:
                        found += metric.data.data_points
        wanted = {key.replace("__", "."): value for key, value in attributes.items()}
        return [
            point
            for point in found
            if wanted.items() <= dict(point.attributes).items()
            and (getattr(point, "count", None) or getattr(point, "value", None))
        ]

    def everything_exported(self) -> str:
        spans = [span.to_json() for span in self.span_exporter.get_finished_spans()]
        logs = [f"{r.body} {dict(r.attributes or {})} {r.event_name}" for r in self.logs()]
        metrics = self.metric_reader.get_metrics_data().to_json()
        return "\n".join([*spans, *logs, metrics])


@pytest.fixture
def lab(monkeypatch, mock_base_url):
    monkeypatch.setattr(config, "OPENAI_BASE_URL", mock_base_url)
    mock_openai.received.clear()
    configure_stdout_logging()
    span_exporter, reader = InMemorySpanExporter(), InMemoryMetricReader()
    log_exporter = InMemoryLogRecordExporter()
    tracer_provider, logger_provider = TracerProvider(), LoggerProvider()
    tracer_provider.add_span_processor(SimpleSpanProcessor(span_exporter))
    logger_provider.add_log_record_processor(SimpleLogRecordProcessor(log_exporter))
    app = create_app(
        Telemetry(tracer_provider, MeterProvider(metric_readers=[reader]), logger_provider)
    )
    with TestClient(app) as client:
        yield Lab(client, span_exporter, reader, log_exporter, app)


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.strip().split("\n\n"):
        name, data = block.split("\n", 1)
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events
