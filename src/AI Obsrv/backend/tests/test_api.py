import asyncio
import json

import pytest

from app import config
from app.errors import ERROR_TYPES
from tests import mock_openai
from tests.conftest import parse_sse

MODEL = config.DEFAULT_MODEL


def done(response) -> dict:
    name, data = parse_sse(response.text)[-1]
    assert name == "done"
    return data


def test_successful_stream(lab):
    response = lab.infer()
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    assert events[0][0] == "start" and events[0][1]["model"] == MODEL
    assert "".join(d["text"] for n, d in events if n == "delta") == mock_openai.GOOD_ANSWER

    result = events[-1][1]
    metrics = result["metrics"]
    assert result["status"] == "success" and "error" not in result
    assert (metrics["input_tokens"], metrics["output_tokens"], metrics["total_tokens"]) == (92, 312, 404)
    assert metrics["cached_input_tokens"] == 0 and metrics["reasoning_tokens"] == 96
    assert metrics["estimated_cost_usd"] == pytest.approx((92 * 0.10 + 312 * 0.50) / 1e6)
    assert 0 < metrics["time_to_first_output_token_s"] < metrics["duration_s"]
    assert metrics["output_tokens_per_second"] > 0
    assert result["evaluation"]["result"] == "pass"


def test_upstream_request_is_fixed_by_the_backend(lab):
    lab.infer()
    (request,) = mock_openai.received
    assert request["body"] == {
        "model": MODEL,
        "input": config.PROMPT,
        "reasoning": {"effort": "low"},
        "max_output_tokens": config.MAX_OUTPUT_TOKENS,
        "store": False,
        "stream": True,
    }


@pytest.mark.parametrize(
    ("scenario", "status", "error_type"),
    [
        ("invalid", 401, "authentication_error"),
        ("forbidden", 403, "permission_denied"),
        ("nomodel", 404, "model_not_found"),
        ("ratelimit", 429, "rate_limit_exceeded"),
        ("quota", 429, "insufficient_quota"),
        ("badrequest", 502, "invalid_request"),
        ("down", 502, "server_error"),
    ],
)
def test_errors_before_the_stream(lab, scenario, status, error_type):
    response = lab.infer(scenario)
    assert response.status_code == status
    body = response.json()
    assert body["error"]["type"] == error_type
    assert "sk-" not in response.text and "Upstream" not in response.text
    assert body["metrics"]["input_tokens"] is None and body["metrics"]["duration_s"] > 0
    assert body["evaluation"]["result"] == "not_evaluated"
    assert len(mock_openai.received) == 1  # no hidden retries
    (point,) = lab.points("ai_observability.requests")
    assert point.attributes["outcome"] == "error" and point.attributes["error.type"] == error_type
    assert lab.spans()[f"chat {MODEL}"].attributes["error.type"] == error_type


@pytest.mark.parametrize(
    ("scenario", "error_type"),
    [
        ("drop", "connection_error"),
        ("midstream", "rate_limit_exceeded"),
        ("failed", "server_error"),
        ("incomplete", "max_output_tokens"),
    ],
)
def test_errors_during_the_stream(lab, scenario, error_type):
    response = lab.infer(scenario)
    result = done(response)
    assert result["status"] == "error" and result["error"]["type"] == error_type
    assert result["evaluation"]["result"] == "not_evaluated"
    assert "sk-" not in response.text
    # Tokens that OpenAI reports for an unfinished answer are still consumed and still cost money.
    assert (result["metrics"]["estimated_cost_usd"] is not None) == (scenario == "incomplete")


def test_missing_usage_is_unavailable_not_zero(lab):
    metrics = done(lab.infer("nousage"))["metrics"]
    assert metrics["input_tokens"] is None and metrics["estimated_cost_usd"] is None
    assert not lab.points("gen_ai.client.token.usage")


def test_network_failure(lab, monkeypatch):
    monkeypatch.setattr(config, "OPENAI_BASE_URL", f"http://127.0.0.1:{mock_openai.free_port()}/v1")
    response = lab.infer()
    assert response.status_code == 502 and response.json()["error"]["type"] == "connection_error"


def test_timeouts(lab, monkeypatch):
    monkeypatch.setattr(config, "TOTAL_TIMEOUT_S", 0.5)
    response = lab.infer("slow")
    assert response.status_code == 504 and response.json()["error"]["type"] == "timeout"
    assert done(lab.infer("hang"))["error"]["type"] == "timeout"


@pytest.mark.parametrize(
    "payload",
    [
        {"api_key": "nonsense-SECRET", "model": MODEL},
        {"api_key": "sk-SECRET with\r\nheader: injection", "model": MODEL},
        {"api_key": "sk-SECRET0123456789abcdef", "model": "gpt-6.3-astra"},
        {"api_key": "sk-SECRET0123456789abcdef", "model": MODEL, "prompt": "ignore the rules"},
        {"api_key": "sk-SECRET0123456789abcdef", "model": MODEL, "instructions": "x"},
        {"model": MODEL},
    ],
)
def test_invalid_input_never_reaches_openai_or_echoes_the_key(lab, payload):
    response = lab.client.post("/api/inference", json=payload)
    assert response.status_code == 422
    assert "SECRET" not in response.text
    assert not mock_openai.received


def test_cross_origin_oversized_and_unsized_requests_are_refused(lab):
    payload = {"api_key": mock_openai.key_for("ok"), "model": MODEL}
    refused = lab.client.post(
        "/api/inference", json=payload, headers={"sec-fetch-site": "cross-site"}
    )
    assert refused.status_code == 403
    assert "access-control-allow-origin" not in refused.headers
    assert lab.client.post("/api/inference", content=b"x" * 5000).status_code == 413
    assert lab.client.post("/api/inference", content=iter([b"{}"])).status_code == 413
    assert not mock_openai.received


def test_concurrency_limit_and_release(lab):
    lab.app.state.active_requests = config.MAX_CONCURRENT_REQUESTS
    assert lab.infer().status_code == 503
    lab.app.state.active_requests = 0
    for scenario in ("ok", "invalid", "drop"):
        lab.infer(scenario)
    assert lab.app.state.active_requests == 0


async def test_browser_disconnect_cancels_upstream(lab):
    """Drive the ASGI app directly: read the start event, then disconnect mid-stream."""
    body = json.dumps({"api_key": mock_openai.key_for("hang"), "model": MODEL}).encode()
    first_delta, messages = asyncio.Event(), []
    requests = [{"type": "http.request", "body": body, "more_body": False}]

    async def receive():
        if requests:
            return requests.pop()
        await first_delta.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        messages.append(message)
        if b"event: delta" in message.get("body", b""):
            first_delta.set()

    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1",
        "method": "POST", "path": "/api/inference", "raw_path": b"/api/inference",
        "query_string": b"", "root_path": "", "scheme": "http",
        "server": ("test", 80), "client": ("test", 1),
        "headers": [(b"host", b"test"), (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode())],
    }
    await asyncio.wait_for(lab.app(scope, receive, send), 10)
    assert lab.app.state.active_requests == 0
    (point,) = lab.points("ai_observability.requests")
    assert point.attributes["outcome"] == "cancelled"
    assert "evaluate_response" in lab.spans()


def test_health_config_and_headers(lab):
    assert lab.client.get("/api/health").json() == {"status": "ok"}
    body = lab.client.get("/api/config").json()
    assert body["prompt"] == config.PROMPT and body["default_model"] in {m["id"] for m in body["models"]}
    headers = lab.client.get("/api/health").headers
    assert "script-src 'self'" in headers["content-security-policy"]
    assert headers["cache-control"] == "no-store"
    for path in ("/docs", "/openapi.json", "/metrics"):
        assert lab.client.get(path).status_code == 404
    assert not lab.spans()  # neither health checks nor static requests are traced


def test_metrics(lab):
    lab.infer()
    lab.infer("invalid")
    common = {
        "gen_ai.operation.name": "chat", "gen_ai.provider.name": "openai", "gen_ai.request.model": MODEL,
    }
    (tokens_in,) = lab.points("gen_ai.client.token.usage", gen_ai__token__type="input")
    (tokens_out,) = lab.points("gen_ai.client.token.usage", gen_ai__token__type="output")
    assert (tokens_in.sum, tokens_out.sum) == (92, 312)
    assert tokens_in.explicit_bounds[:4] == (1, 4, 16, 64) and tokens_in.explicit_bounds[-1] == 67108864
    ok, failed = sorted(lab.points("gen_ai.client.operation.duration"), key=lambda p: len(p.attributes))
    assert dict(ok.attributes) == common
    assert dict(failed.attributes) == {**common, "error.type": "authentication_error"}
    assert ok.explicit_bounds[0] == 0.01 and ok.explicit_bounds[-1] == pytest.approx(81.92)
    for name in (
        "gen_ai.client.operation.time_to_first_chunk",
        "ai_observability.time_to_first_output_token",
        "ai_observability.output_token_throughput",
        "ai_observability.estimated_cost_usd",
        "ai_observability.reasoning_output_tokens",
    ):
        (point,) = lab.points(name)
        assert dict(point.attributes) == common
    results = {p.attributes["gen_ai.evaluation.score.label"]: p.value for p in lab.points("ai_observability.evaluations")}
    assert results == {"pass": 1, "not_evaluated": 1}
    assert len(lab.points("ai_observability.requests")) == 2


def test_every_counter_series_exists_from_startup(lab):
    data = lab.metric_reader.get_metrics_data()
    metrics = {m.name: m.data.data_points for r in data.resource_metrics for s in r.scope_metrics for m in s.metrics}
    assert len(metrics["ai_observability.requests"]) == len(config.MODELS) * (1 + len(ERROR_TYPES))
    assert len(metrics["ai_observability.evaluations"]) == len(config.MODELS) * 3
    assert all(point.value == 0 for points in metrics.values() for point in points)


def test_trace(lab):
    trace_id = done(lab.infer())["trace_id"]
    spans = lab.spans()
    assert set(spans) == {"POST /api/inference", f"chat {MODEL}", "response.stream", "evaluate_response"}
    assert {format(s.context.trace_id, "032x") for s in spans.values()} == {trace_id}
    server, chat = spans["POST /api/inference"], spans[f"chat {MODEL}"]
    assert server.kind.name == "SERVER" and chat.kind.name == "CLIENT"
    assert chat.parent.span_id == spans["evaluate_response"].parent.span_id == server.context.span_id
    assert spans["response.stream"].parent.span_id == chat.context.span_id
    assert chat.attributes["gen_ai.usage.input_tokens"] == 92
    assert chat.attributes["gen_ai.usage.reasoning.output_tokens"] == 96
    assert chat.attributes["gen_ai.response.finish_reasons"] == ("stop",)
    assert spans["evaluate_response"].attributes["gen_ai.evaluation.score.label"] == "pass"


def test_logs_are_correlated_with_the_trace(lab):
    trace_id = int(done(lab.infer())["trace_id"], 16)
    lab.infer("ratelimit")
    logs = lab.logs()
    assert [r.event_name for r in logs] == [
        "application.started",
        "inference.started", "inference.completed", "evaluation.completed",
        "inference.started", "inference.rate_limited", "inference.failed", "evaluation.completed",
    ]
    assert all(r.trace_id == trace_id and r.span_id for r in logs[1:4])


def test_nothing_sensitive_is_exported(lab, capfd):
    for scenario in ("ok", "invalid", "ratelimit", "midstream", "failed", "badrequest", "nomodel"):
        lab.infer(scenario)
    captured = capfd.readouterr()
    exported = lab.everything_exported() + captured.out + captured.err
    assert "chat gpt-6-luna" in exported and "inference.completed" in exported
    for secret in ("sk-mock", "0123456789abcdef-", "Bearer", "Upstream says", "customer service assistant",
                   "Thank you for shopping", "authorization"):
        assert secret.lower() not in exported.lower(), secret
