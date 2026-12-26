# AI Observability Lab

A small website that sends one fixed prompt to an OpenAI model and turns the result into real metrics, traces and logs. It is the telemetry generator for the AI observability section of *Mastering Observability with Grafana, OpenTelemetry, and Prometheus*.

Students enter their own OpenAI API key, choose a model and select **Generate AI Response**. The browser shows measurements for that one request. Prometheus, Mimir, Tempo and Loki receive the telemetry through the course's existing Alloy pipeline.

![The lab after a completed request, using a simulated OpenAI response](docs/screenshots/qhd-2560x1440-completed.png)

*The screenshots use a simulated OpenAI response, so no paid request was made.*

## Architecture

```text
Browser ── same origin ──> FastAPI (serves the React site and the API, port 8080) ──> api.openai.com
                              │
                              │ OTLP/gRPC
                              v
                        Grafana Alloy :4317
                              ├──> Prometheus and Mimir (metrics, by remote write)
                              ├──> Tempo (traces)
                              └──> Loki (logs)
```

These routes match the `alloy_config` in `docker/docker-compose.yml`. The app adds no collector, database or scrape endpoint.

## Project structure

| Path | Contents |
|---|---|
| `backend/app/config.py` | The prompt, limits and fixed OpenAI address |
| `backend/app/model_catalog.json` | Model allowlist and prices, with their source and verification date |
| `backend/app/inference.py` | The OpenAI call, streaming and recording of every signal |
| `backend/app/telemetry.py` | OpenTelemetry providers, instruments and structured logging |
| `backend/app/evaluation.py` | The deterministic answer check |
| `backend/app/usage.py` | Token extraction, cost and throughput |
| `backend/app/errors.py` | Error types and safe messages |
| `backend/tests/` | Backend tests and the fake OpenAI API |
| `frontend/src/` | React website |
| `frontend/tests/`, `frontend/e2e/` | Component tests and Playwright checks |
| `docker-compose.proposed.yml` | Proposed service definition |

## Build and run

Only Docker is needed. Run these commands from this directory.

```bash
docker build -t grafana-otel-ai-observability:latest .
```

With the course stack running, attach the container to its network. Compose names that network `docker_monitoring`.

```bash
docker run --rm --name ai-observability --network docker_monitoring -p 8080:8080 \
  -e OTEL_EXPORTER_OTLP_ENDPOINT=http://alloy:4317 \
  grafana-otel-ai-observability:latest
```

Open <http://localhost:8080>. The site also works without the course stack, but its telemetry is then dropped.

To check that the image builds for both architectures without publishing it:

```bash
docker buildx build --platform linux/amd64,linux/arm64 -t grafana-otel-ai-observability:latest .
```

### Docker Compose

`docker-compose.proposed.yml` contains the proposed service. The existing Compose file has not been changed. Either copy the service into it, or overlay the file from the repository root:

```bash
docker compose -f docker/docker-compose.yml -f "src/AI Obsrv/docker-compose.proposed.yml" \
  up -d --no-deps ai-observability
```

Port 8080 is not used by any other service in the course stack. If you adopt the service, consider adding 8080 to `docker/checkports.sh`.

## OpenTelemetry configuration

| Variable | Value | Set in |
|---|---|---|
| `OTEL_SERVICE_NAME` | `ai-observability` | Image |
| `OTEL_EXPORTER_OTLP_PROTOCOL` | `grpc` (`http/protobuf` also works) | Image |
| `OTEL_METRIC_EXPORT_INTERVAL` | `15000` | Image |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://alloy:4317` | Deployment |

### Which semantic conventions

The GenAI conventions are still in development, and they changed recently. This app follows **v1.41.0** of the OpenTelemetry semantic conventions, the last version that defines `gen_ai.client.token.usage` and uses `gen_ai.client.operation.duration` for inference.

On 21 November 2026 the conventions moved to [their own repository](https://github.com/open-telemetry/semantic-conventions-genai). Its v0.1.0 release renames these metrics:

| This app (v1.41.0) | Newer name (GenAI v0.1.0) |
|---|---|
| `gen_ai.client.token.usage` with `gen_ai.token.type` | `gen_ai.client.inference.operation.input_tokens` and `gen_ai.client.inference.operation.output_tokens` |
| `gen_ai.client.operation.duration` | `gen_ai.client.inference.duration` |
| `gen_ai.client.operation.time_to_first_chunk` | `gen_ai.client.inference.time_to_first_chunk` |

## Metric catalogue

Every metric carries `gen_ai.operation.name` (`chat`), `gen_ai.provider.name` (`openai`) and `gen_ai.request.model`. The Prometheus names were read from a Prometheus instance fed by the course's Alloy configuration.

| OpenTelemetry instrument | Type | Unit | Extra attributes | Name in Prometheus |
|---|---|---|---|---|
| `gen_ai.client.token.usage` | Histogram | `{token}` | `gen_ai.token.type` | `gen_ai_client_token_usage_{bucket,sum,count}` |
| `gen_ai.client.operation.duration` | Histogram | `s` | `error.type` on failure | `gen_ai_client_operation_duration_seconds_{bucket,sum,count}` |
| `gen_ai.client.operation.time_to_first_chunk` | Histogram | `s` | | `gen_ai_client_operation_time_to_first_chunk_seconds_{bucket,sum,count}` |
| `ai_observability.time_to_first_output_token` | Histogram | `s` | | `ai_observability_time_to_first_output_token_seconds_{bucket,sum,count}` |
| `ai_observability.output_token_throughput` | Histogram | `{token}/s` | | `ai_observability_output_token_throughput_per_second_{bucket,sum,count}` |
| `ai_observability.requests` | Counter | `{request}` | `outcome`, `error.type` | `ai_observability_requests_total` |
| `ai_observability.cached_input_tokens` | Counter | `{token}` | | `ai_observability_cached_input_tokens_total` |
| `ai_observability.reasoning_output_tokens` | Counter | `{token}` | | `ai_observability_reasoning_output_tokens_total` |
| `ai_observability.estimated_cost_usd` | Counter | `{USD}` | | `ai_observability_estimated_cost_usd_total` |
| `ai_observability.evaluations` | Counter | `{evaluation}` | `gen_ai.evaluation.name`, `gen_ai.evaluation.score.label` | `ai_observability_evaluations_total` |

In Prometheus, dots in attribute names become underscores, for example `gen_ai_request_model`. The service name becomes `job="ai-observability"`. The FastAPI instrumentation also exports the `http_server_*` metrics that the other course services produce.

Attribute values are bounded:

- `outcome`: `success`, `error`, `cancelled`
- `gen_ai.evaluation.score.label`: `pass`, `fail`, `not_evaluated`
- `error.type`: `authentication_error`, `permission_denied`, `model_not_found`, `rate_limit_exceeded`, `insufficient_quota`, `invalid_request`, `timeout`, `connection_error`, `server_error`, `max_output_tokens`, `content_filter`, `internal_error`, `cancelled`

### Two kinds of "first"

- **Time to first chunk** ends when OpenAI sends anything, usually an event that says the response was created.
- **Time to first output token** ends when the first visible text arrives. For a reasoning model it includes the time spent reasoning.

## Example queries

All of these returned data in an isolated Prometheus fed by the course's Alloy configuration and simulated OpenAI responses. **They have not been run against the course's own Prometheus instance.**

LLM request rate, by model:

```promql
sum by (gen_ai_request_model) (rate(ai_observability_requests_total[5m]))
```

LLM error rate, as a fraction of requests:

```promql
sum(rate(ai_observability_requests_total{outcome="error"}[5m])) / sum(rate(ai_observability_requests_total[5m]))
```

Rate-limit errors in the last hour:

```promql
sum(increase(ai_observability_requests_total{error_type=~"rate_limit_exceeded|insufficient_quota"}[1h]))
```

Input and output tokens per second:

```promql
sum by (gen_ai_token_type) (rate(gen_ai_client_token_usage_sum[5m]))
```

Cumulative tokens since the app started:

```promql
sum by (gen_ai_token_type) (gen_ai_client_token_usage_sum)
```

Cumulative estimated cost in USD since the app started:

```promql
sum(ai_observability_estimated_cost_usd_total)
```

Estimated cost in USD over the last hour, which survives restarts:

```promql
sum(increase(ai_observability_estimated_cost_usd_total[1h]))
```

P95 request latency (use 0.5 or 0.99 for P50 or P99):

```promql
histogram_quantile(0.95, sum by (le) (rate(gen_ai_client_operation_duration_seconds_bucket[5m])))
```

P95 time to first output token:

```promql
histogram_quantile(0.95, sum by (le) (rate(ai_observability_time_to_first_output_token_seconds_bucket[5m])))
```

Median token generation throughput, by model:

```promql
histogram_quantile(0.5, sum by (le, gen_ai_request_model) (rate(ai_observability_output_token_throughput_per_second_bucket[5m])))
```

Response evaluation pass rate:

```promql
sum(increase(ai_observability_evaluations_total{gen_ai_evaluation_score_label="pass"}[1h])) / sum(increase(ai_observability_evaluations_total{gen_ai_evaluation_score_label=~"pass|fail"}[1h]))
```

Estimated cost per request that passed evaluation:

```promql
sum(increase(ai_observability_estimated_cost_usd_total[1h])) / sum(increase(ai_observability_evaluations_total{gen_ai_evaluation_score_label="pass"}[1h]))
```

**With few requests:** counters start at zero when the app starts, so even the first request shows up in `rate()` and `increase()`. Histograms cannot do this. Percentiles appear only after a second request to the same model in a later 15-second export. Send a few requests before you demonstrate them.

## Traces and logs

A successful request produces this trace. Paste the trace ID from the website into Tempo.

```text
POST /api/inference            server span
├── chat gpt-6-luna            client span with the gen_ai.* attributes and token usage
│   └── response.stream        has a first_output_token event
└── evaluate_response          evaluation result and score
```

The logs are `Application started`, `Inference request started`, `completed`, `failed` or `cancelled`, `Rate limit encountered` and `Response evaluation completed`. The same records go to the container's standard output as JSON. To find the logs for one trace:

```logql
{service_name="ai-observability"} | trace_id="<trace ID>"
```

The client span also makes an `ai-observability → openai` edge in the service graph.

## How the numbers are calculated

**Tokens** come from the `usage` object that OpenAI returns, never from counting characters. When OpenAI reports no value, the website shows *Not available* and no metric is recorded. That is different from zero.

**Cached input tokens** will normally be 0. OpenAI caches only prompts of at least 1,024 tokens, and this one is far shorter.

**Throughput** is visible output tokens divided by the time between the first and last streamed text. Reasoning tokens are excluded because they are generated before the first visible text.

**Estimated cost** uses the prices in `backend/app/model_catalog.json`:

```text
(input − cached − cache writes) × input price
+ cached × cached price + cache writes × cache-write price
+ output (including reasoning) × output price
```

It is an estimate, not a bill. It uses Standard-tier list prices and ignores discounts, taxes and the surcharge for regional processing. A failed or cancelled request may still be billed even when no usage reaches the app.

When prices change, update the catalogue and its `verified_on` date, then rebuild the image. The models were chosen because they are economical and had no announced shutdown on 26 December 2026. `gpt-4o-mini` and `gpt-4.1-mini` were left out because OpenAI shuts them down on 14 January 2027.

**Response evaluation** checks that $1,700, $170 and $1,530 each appear next to wording that gives them the right meaning: original total, discount and final amount. The right numbers in the wrong roles fail. Only complete answers are evaluated, and no second LLM request is made.

This checks correctness for one specific task. It is not a general way to detect hallucinations. It works on text patterns, so unusual wording can fail a correct answer, and a contradiction elsewhere in the answer can go unnoticed.

## Security

- The API key lives in the page's memory and is sent only with an inference request, in the request body. It is never written to browser storage, cookies, URLs, files, logs, metrics or traces.
- The backend creates an OpenAI client for each request and closes it afterwards. There is no shared or fallback key.
- The upstream address is fixed in code. Setting `OPENAI_BASE_URL` has no effect.
- The backend accepts only a key and an allowlisted model. Requests with any other field, such as a prompt, are rejected.
- Requests have a 2,048-token output limit, a 120-second time limit, a 4 KB body limit and no automatic retries. At most eight run at once.
- Cross-origin requests are refused, and a strict Content Security Policy blocks third-party scripts, images and connections.
- Upstream error text is replaced with fixed messages, because OpenAI includes part of the key in some errors.
- The container runs as a non-root user and works with a read-only filesystem.

Recommended for students: create a dedicated OpenAI project with a low budget, use a key from that project, and revoke it after the course.

**The app has no login.** It is meant for a student's own computer. If you host it for others, put it behind an HTTPS reverse proxy that has authentication, serves the app at the root of a hostname, and does not log request bodies. Without HTTPS, keys cross the network unencrypted.

## Testing

The tests use a fake OpenAI API in `backend/tests/mock_openai.py`, so they never make paid requests.

```bash
# Backend
docker build --target test .

# Frontend (needs Node.js, for development only)
cd frontend && npm ci && npm test

# Browser checks and screenshots: first start the app with the fake API, from this directory
docker run -d --name lab-mock -p 18081:8080 -v "$PWD/backend/tests:/app/tests:ro" \
  grafana-otel-ai-observability:latest python -m tests.run_with_mock
cd frontend && npx playwright install chromium && npm run e2e
```

With the fake API running, the key selects the scenario, for example `sk-mock-demo-0123456789abcdef`, `sk-mock-ratelimit-0123456789abcdef` or `sk-mock-demo-wrong-0123456789abcdef`.

## Troubleshooting

| Problem | What to check |
|---|---|
| No telemetry in Grafana | Wait 15 seconds for the next export. Then check that the container is on the `docker_monitoring` network and look for export errors in `docker logs ai-observability`. |
| Percentile panels are empty | Send a few more requests. See *With few requests* above. |
| A new trace is missing from Tempo search | Search can lag behind. Look it up by trace ID instead. |
| "OpenAI rejected this API key" | The key is incomplete, revoked or belongs to a deleted project. |
| "No remaining quota" | Add credit to the OpenAI project or raise its limit. A ChatGPT subscription does not include API credit. |
| "Does not have access to the selected model" | Choose another model or change the project's model permissions. |
| Text arrives all at once behind a proxy | Turn off response buffering for `/api/inference`. |
| The copy button is blocked | Browsers allow clipboard access only over HTTPS or on localhost. |
| Port 8080 is in use | Publish another port, for example `-p 8090:8080`. |
