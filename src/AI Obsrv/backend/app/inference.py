"""One instrumented OpenAI Responses API call, streamed as server-sent events."""

import asyncio
import json
import time
from collections.abc import AsyncIterator
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

import anyio
import httpx2
import openai
from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.logs import SeverityNumber
from opentelemetry.trace import Span, SpanKind, Status, StatusCode

from . import config
from .errors import RATE_LIMIT_TYPES, InferenceError, classify, error_type_for_code, outcome_for
from .evaluation import EVALUATION_NAME, NOT_EVALUATED, Evaluation, evaluate
from .telemetry import Telemetry, base_attributes, evaluation_attributes
from .usage import Usage, estimate_cost_usd, extract_usage, output_throughput

TEXT_EVENTS = {"response.output_text.delta", "response.refusal.delta"}
FINAL_EVENTS = {"response.completed", "response.incomplete", "response.failed"}


def sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


class Inference:
    """Lifecycle: `open()`, then iterate `events()`, then always `close()`."""

    def __init__(self, telemetry: Telemetry, model: config.Model, api_key: str) -> None:
        self._telemetry = telemetry
        self._model = model
        self._attributes = base_attributes(model.id)
        self._request_context = otel_context.get_current()
        self._client = openai.AsyncOpenAI(
            api_key=api_key,
            base_url=config.OPENAI_BASE_URL,
            timeout=httpx2.Timeout(config.READ_TIMEOUT_S, connect=config.CONNECT_TIMEOUT_S),
            max_retries=0,  # One click is one upstream request, so measurements stay honest.
        )
        self._stream: openai.AsyncStream[Any] | None = None
        self._stream_span: Span | None = None
        self._finished = False
        self.summary: dict[str, Any] = {}

        self._text: list[str] = []
        self._usage: Usage | None = None
        self._response_model: str | None = None
        self._first_chunk_at: float | None = None
        self._first_output_at: float | None = None
        self._last_output_at: float | None = None

        self.timestamp = datetime.now(UTC).isoformat(timespec="milliseconds")
        self._span = telemetry.tracer.start_span(
            f"chat {model.id}",
            context=self._request_context,
            kind=SpanKind.CLIENT,
            attributes={
                **self._attributes,
                "openai.api.type": "responses",
                "gen_ai.request.stream": True,
                "gen_ai.request.max_tokens": config.MAX_OUTPUT_TOKENS,
                "gen_ai.output.type": "text",
                "server.address": "api.openai.com",
                "server.port": 443,
                "peer.service": "openai",
            },
        )
        self._started_at = time.perf_counter()

    @property
    def trace_id(self) -> str:
        return trace.format_trace_id(self._span.get_span_context().trace_id)

    async def open(self) -> None:
        """Send the request and wait for the response headers. Raises InferenceError."""
        with self._in_span():
            self._telemetry.log(
                "inference.started", "Inference request started", model=self._model.id
            )
        self._started_at = time.perf_counter()
        try:
            async with asyncio.timeout(config.TOTAL_TIMEOUT_S):
                self._stream = await self._client.responses.create(
                    model=self._model.id,
                    input=config.PROMPT,
                    reasoning={"effort": self._model.reasoning_effort},
                    max_output_tokens=config.MAX_OUTPUT_TOKENS,
                    store=False,
                    stream=True,
                )
        except Exception as error:
            failure = classify(error)
            self._finish(failure.type)
            raise failure from None

    async def events(self) -> AsyncIterator[str]:
        yield sse(
            "start",
            {"model": self._model.id, "timestamp": self.timestamp, "trace_id": self.trace_id},
        )
        try:
            async for delta in self._read_stream():
                yield sse("delta", {"text": delta})
        except Exception as error:
            failure = classify(error)
            summary = self._finish(failure.type)
            yield sse("done", {**summary, "error": {"type": failure.type, "message": failure.message}})
        else:
            yield sse("done", self._finish(None))

    async def close(self) -> None:
        """Release the connection. An unfinished request counts as cancelled by the browser."""
        self._finish("cancelled")
        with anyio.CancelScope(shield=True):
            try:
                if self._stream is not None:
                    await self._stream.close()
                await self._client.close()
            except Exception:  # The result is already recorded; a failed close changes nothing.
                pass

    async def _read_stream(self) -> AsyncIterator[str]:
        assert self._stream is not None
        iterator = aiter(self._stream)
        self._stream_span = self._telemetry.tracer.start_span(
            "response.stream", context=trace.set_span_in_context(self._span)
        )
        while True:
            remaining = self._started_at + config.TOTAL_TIMEOUT_S - time.perf_counter()
            try:
                event = await asyncio.wait_for(anext(iterator), max(remaining, 0))
            except StopAsyncIteration:
                # The connection ended without a final event, so the answer may be truncated.
                raise InferenceError("connection_error") from None

            now = time.perf_counter()
            if self._first_chunk_at is None:
                self._first_chunk_at = now

            if event.type in TEXT_EVENTS and event.delta:
                if self._first_output_at is None:
                    self._first_output_at = now
                    self._stream_span.add_event("first_output_token")
                self._last_output_at = now
                self._text.append(event.delta)
                yield event.delta
            elif event.type in FINAL_EVENTS:
                self._read_final_response(event.type, event.response)
                return
            elif event.type == "error":
                raise InferenceError(error_type_for_code(event.code))

    def _read_final_response(self, event_type: str, response: Any) -> None:
        self._usage = extract_usage(response.usage)
        self._response_model = response.model
        self._span.set_attribute("gen_ai.response.id", response.id)
        if event_type == "response.failed":
            raise InferenceError(error_type_for_code(getattr(response.error, "code", None)))
        if event_type == "response.incomplete":
            reason = getattr(response.incomplete_details, "reason", None)
            raise InferenceError(
                "content_filter" if reason == "content_filter" else "max_output_tokens"
            )

    def _finish(self, error_type: str | None) -> dict[str, Any]:
        """Record every signal exactly once and return the summary for the browser."""
        if self._finished:
            return self.summary
        self._finished = True
        ended_at = time.perf_counter()

        def since_start(moment: float | None) -> float | None:
            return None if moment is None else moment - self._started_at

        duration = ended_at - self._started_at
        first_chunk = since_start(self._first_chunk_at)
        first_output = since_start(self._first_output_at)
        usage = self._usage
        cost = estimate_cost_usd(usage, self._model) if usage else None
        throughput = output_throughput(usage, self._first_output_at, self._last_output_at)
        outcome = outcome_for(error_type)

        if self._stream_span is not None:
            self._stream_span.end()
        self._end_inference_span(error_type, first_chunk)

        # Recording inside the span lets Prometheus exemplars link back to this trace.
        with self._in_span():
            self._record_metrics(error_type, outcome, duration, first_chunk, first_output, throughput, cost)
            self._log_result(error_type, outcome, duration, first_output, cost)
        evaluation = self._evaluate(error_type)

        self.summary = {
            "status": outcome,
            "timestamp": self.timestamp,
            "trace_id": self.trace_id,
            "model": self._model.id,
            "response_model": self._response_model,
            "metrics": {
                "input_tokens": usage and usage.input_tokens,
                "output_tokens": usage and usage.output_tokens,
                "total_tokens": usage and usage.total_tokens,
                "cached_input_tokens": usage and usage.cached_input_tokens,
                "reasoning_tokens": usage and usage.reasoning_tokens,
                "duration_s": duration,
                "time_to_first_output_token_s": first_output,
                "output_tokens_per_second": throughput,
                "estimated_cost_usd": cost,
            },
            "evaluation": {
                "result": evaluation.result,
                "checks": [asdict(check) for check in evaluation.checks],
            },
        }
        return self.summary

    def _in_span(self):
        return trace.use_span(self._span, end_on_exit=False)

    def _end_inference_span(self, error_type: str | None, first_chunk: float | None) -> None:
        span, usage = self._span, self._usage
        if self._response_model:
            span.set_attribute("gen_ai.response.model", self._response_model)
        if first_chunk is not None:
            span.set_attribute("gen_ai.response.time_to_first_chunk", first_chunk)
        if usage:
            span.set_attribute("gen_ai.usage.input_tokens", usage.input_tokens)
            span.set_attribute("gen_ai.usage.output_tokens", usage.output_tokens)
            if usage.cached_input_tokens is not None:
                span.set_attribute("gen_ai.usage.cache_read.input_tokens", usage.cached_input_tokens)
            if usage.cache_write_tokens is not None:
                span.set_attribute("gen_ai.usage.cache_creation.input_tokens", usage.cache_write_tokens)
            if usage.reasoning_tokens is not None:
                span.set_attribute("gen_ai.usage.reasoning.output_tokens", usage.reasoning_tokens)
        if error_type is None:
            span.set_attribute("gen_ai.response.finish_reasons", ["stop"])
        else:
            span.set_attribute("error.type", error_type)
            if error_type != "cancelled":
                span.set_status(Status(StatusCode.ERROR, error_type))
        span.end()

    def _record_metrics(
        self,
        error_type: str | None,
        outcome: str,
        duration: float,
        first_chunk: float | None,
        first_output: float | None,
        throughput: float | None,
        cost: float | None,
    ) -> None:
        telemetry, attributes, usage = self._telemetry, self._attributes, self._usage
        result = {**attributes, "error.type": error_type} if error_type else attributes
        telemetry.requests.add(1, {**result, "outcome": outcome})
        telemetry.operation_duration.record(duration, result)
        if first_chunk is not None:
            telemetry.time_to_first_chunk.record(first_chunk, attributes)
        if first_output is not None:
            telemetry.time_to_first_output_token.record(first_output, attributes)
        if throughput is not None:
            telemetry.throughput.record(throughput, attributes)
        if cost is not None:
            telemetry.estimated_cost.add(cost, attributes)
        if usage:
            telemetry.token_usage.record(
                usage.input_tokens, {**attributes, "gen_ai.token.type": "input"}
            )
            telemetry.token_usage.record(
                usage.output_tokens, {**attributes, "gen_ai.token.type": "output"}
            )
            telemetry.cached_input_tokens.add(usage.cached_input_tokens or 0, attributes)
            telemetry.reasoning_output_tokens.add(usage.reasoning_tokens or 0, attributes)

    def _log_result(
        self,
        error_type: str | None,
        outcome: str,
        duration: float,
        first_output: float | None,
        cost: float | None,
    ) -> None:
        fields = {
            "model": self._model.id,
            "outcome": outcome,
            "error_type": error_type,
            "duration_s": round(duration, 3),
        }
        if error_type in RATE_LIMIT_TYPES:
            self._telemetry.log(
                "inference.rate_limited",
                "Rate limit encountered",
                SeverityNumber.WARN,
                model=self._model.id,
                error_type=error_type,
            )
        if error_type is None:
            self._telemetry.log(
                "inference.completed",
                "Inference request completed",
                **fields,
                time_to_first_output_token_s=first_output and round(first_output, 3),
                input_tokens=self._usage and self._usage.input_tokens,
                output_tokens=self._usage and self._usage.output_tokens,
                estimated_cost_usd=cost and round(cost, 8),
            )
        elif error_type == "cancelled":
            self._telemetry.log("inference.cancelled", "Inference request cancelled", **fields)
        else:
            self._telemetry.log(
                "inference.failed", "Inference request failed", SeverityNumber.ERROR, **fields
            )

    def _evaluate(self, error_type: str | None) -> Evaluation:
        """Evaluate complete answers only. A partial answer says nothing about correctness."""
        with self._telemetry.tracer.start_as_current_span(
            "evaluate_response",
            context=self._request_context,
            attributes={"gen_ai.evaluation.name": EVALUATION_NAME},
        ) as span:
            evaluation = (
                evaluate("".join(self._text)) if error_type is None else Evaluation(NOT_EVALUATED)
            )
            span.set_attribute("gen_ai.evaluation.score.label", evaluation.result)
            if evaluation.score is not None:
                span.set_attribute("gen_ai.evaluation.score.value", evaluation.score)
            self._telemetry.evaluations.add(
                1, evaluation_attributes(self._model.id, evaluation.result)
            )
            self._telemetry.log(
                "evaluation.completed",
                "Response evaluation completed",
                model=self._model.id,
                evaluation=EVALUATION_NAME,
                result=evaluation.result,
                score=evaluation.score and round(evaluation.score, 3),
            )
        return evaluation
