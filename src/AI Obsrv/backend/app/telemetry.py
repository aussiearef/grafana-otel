"""OpenTelemetry providers, instruments and structured logging.

GenAI names follow the OpenTelemetry semantic conventions v1.41.0. Instruments under
`ai_observability.` cover what those conventions do not define.
"""

import json
import logging
import os
import sys
from dataclasses import dataclass

from opentelemetry import trace
from opentelemetry.logs import SeverityNumber
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from .config import MODELS, VERSION
from .errors import ERROR_TYPES, outcome_for
from .evaluation import EVALUATION_NAME, FAIL, NOT_EVALUATED, PASS

SCHEMA_URL = "https://opentelemetry.io/schemas/1.41.0"
SCOPE = "ai_observability"
SHUTDOWN_TIMEOUT_MS = 1000

# Boundaries prescribed by the semantic conventions.
TOKEN_BUCKETS = [4**n for n in range(14)]
DURATION_BUCKETS = [0.01 * 2**n for n in range(14)]
THROUGHPUT_BUCKETS = [5, 10, 20, 30, 40, 50, 60, 80, 100, 125, 150, 200, 250, 300, 400, 600, 1000]

_stdout = logging.getLogger("ai_observability.stdout")


def base_attributes(model_id: str) -> dict[str, str]:
    return {
        "gen_ai.operation.name": "chat",
        "gen_ai.provider.name": "openai",
        "gen_ai.request.model": model_id,
    }


@dataclass
class Telemetry:
    tracer_provider: TracerProvider
    meter_provider: MeterProvider
    logger_provider: LoggerProvider

    def __post_init__(self) -> None:
        self.tracer = self.tracer_provider.get_tracer(SCOPE, VERSION, schema_url=SCHEMA_URL)
        self._logger = self.logger_provider.get_logger(SCOPE, VERSION, schema_url=SCHEMA_URL)
        meter = self.meter_provider.get_meter(SCOPE, VERSION, schema_url=SCHEMA_URL)

        # Standard GenAI instruments
        self.token_usage = meter.create_histogram(
            "gen_ai.client.token.usage",
            unit="{token}",
            description="Number of input and output tokens used.",
            explicit_bucket_boundaries_advisory=TOKEN_BUCKETS,
        )
        self.operation_duration = meter.create_histogram(
            "gen_ai.client.operation.duration",
            unit="s",
            description="GenAI operation duration.",
            explicit_bucket_boundaries_advisory=DURATION_BUCKETS,
        )
        self.time_to_first_chunk = meter.create_histogram(
            "gen_ai.client.operation.time_to_first_chunk",
            unit="s",
            description="Time to receive the first chunk of the response stream.",
            explicit_bucket_boundaries_advisory=DURATION_BUCKETS,
        )

        # Custom instruments
        self.time_to_first_output_token = meter.create_histogram(
            "ai_observability.time_to_first_output_token",
            unit="s",
            description="Time until the first visible output text, including any reasoning.",
            explicit_bucket_boundaries_advisory=DURATION_BUCKETS,
        )
        self.throughput = meter.create_histogram(
            "ai_observability.output_token_throughput",
            unit="{token}/s",
            description="Visible output tokens generated per second after the first output token.",
            explicit_bucket_boundaries_advisory=THROUGHPUT_BUCKETS,
        )
        self.requests = meter.create_counter(
            "ai_observability.requests",
            unit="{request}",
            description="LLM requests by outcome and error type.",
        )
        self.cached_input_tokens = meter.create_counter(
            "ai_observability.cached_input_tokens",
            unit="{token}",
            description="Input tokens served from the OpenAI prompt cache.",
        )
        self.reasoning_output_tokens = meter.create_counter(
            "ai_observability.reasoning_output_tokens",
            unit="{token}",
            description="Output tokens used for reasoning.",
        )
        self.estimated_cost = meter.create_counter(
            "ai_observability.estimated_cost_usd",
            unit="{USD}",
            description="Estimated inference cost in USD, from token usage and list prices.",
        )
        self.evaluations = meter.create_counter(
            "ai_observability.evaluations",
            unit="{evaluation}",
            description="Response evaluations by result.",
        )
        self._initialise_counters()

    def _initialise_counters(self) -> None:
        """Export every counter series at zero from startup.

        Prometheus cannot see an increase in a series that first appears with the value 1, so
        without this rate() and increase() would miss each student's first request.
        """
        for model_id in MODELS:
            attributes = base_attributes(model_id)
            self.requests.add(0, {**attributes, "outcome": "success"})
            for error_type in ERROR_TYPES:
                self.requests.add(
                    0, {**attributes, "outcome": outcome_for(error_type), "error.type": error_type}
                )
            for label in (PASS, FAIL, NOT_EVALUATED):
                self.evaluations.add(0, evaluation_attributes(model_id, label))
            for counter in (
                self.cached_input_tokens,
                self.reasoning_output_tokens,
                self.estimated_cost,
            ):
                counter.add(0, attributes)

    def log(
        self,
        event: str,
        message: str,
        severity: SeverityNumber = SeverityNumber.INFO,
        **attributes: str | int | float | bool | None,
    ) -> None:
        """Emit one structured record to OTLP and to stdout, correlated with the current span.

        Callers pass only bounded values and measurements: never keys, prompts, responses or
        upstream error text.
        """
        fields = {key: value for key, value in attributes.items() if value is not None}
        body = " ".join([message, *(f"{key}={value}" for key, value in fields.items())])
        self._logger.emit(
            severity_number=severity,
            severity_text=severity.name,
            body=body,
            attributes=fields,
            event_name=event,
        )
        record = {"severity": severity.name, "event": event, "message": message, **fields}
        span_context = trace.get_current_span().get_span_context()
        if span_context.is_valid:
            record["trace_id"] = trace.format_trace_id(span_context.trace_id)
            record["span_id"] = trace.format_span_id(span_context.span_id)
        _stdout.info(json.dumps(record))

    def shutdown(self) -> None:
        """Flush what is buffered, without outliving Docker's stop grace period."""
        self.tracer_provider.shutdown()
        self.logger_provider.shutdown(timeout_millis=SHUTDOWN_TIMEOUT_MS)
        self.meter_provider.shutdown(timeout_millis=SHUTDOWN_TIMEOUT_MS)


def evaluation_attributes(model_id: str, label: str) -> dict[str, str]:
    return {
        **base_attributes(model_id),
        "gen_ai.evaluation.name": EVALUATION_NAME,
        "gen_ai.evaluation.score.label": label,
    }


def configure_stdout_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    _stdout.handlers = [handler]
    _stdout.setLevel(logging.INFO)
    _stdout.propagate = False


def create_otlp_telemetry() -> Telemetry:
    """Build providers that export over OTLP. Endpoint and headers come from OTEL_* variables."""
    protocol = os.environ.get("OTEL_EXPORTER_OTLP_PROTOCOL", "grpc")
    if protocol == "grpc":
        from opentelemetry.exporter.otlp.proto.grpc.log_exporter import OTLPLogExporter
        from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
        from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
    elif protocol == "http/protobuf":
        from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    else:
        raise ValueError("OTEL_EXPORTER_OTLP_PROTOCOL must be 'grpc' or 'http/protobuf'")

    service_name = os.environ.get("OTEL_SERVICE_NAME", "ai-observability")
    resource = Resource.create({"service.name": service_name, "service.version": VERSION})

    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    logger_provider = LoggerProvider(resource=resource)
    logger_provider.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter()))
    meter_provider = MeterProvider(
        resource=resource, metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter())]
    )
    return Telemetry(tracer_provider, meter_provider, logger_provider)
