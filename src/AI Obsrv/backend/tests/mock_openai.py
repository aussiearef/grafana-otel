"""A fake OpenAI Responses API. The API key selects the scenario, so no paid call is ever made."""

import asyncio
import json
import socket
import threading
import time

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

GOOD_ANSWER = """Hi there! Thank you for shopping with us. Here is how your total was worked out:

| Item | Price |
| --- | ---: |
| Laptop | $1,200 |
| Monitor | $350 |
| Keyboard | $150 |

- **Original total:** $1,200 + $350 + $150 = **$1,700**
- **Discount (10%):** 10% × $1,700 = **$170**
- **Final amount payable:** $1,700 − $170 = **$1,530**

You saved **$170** on this order. Enjoy your new setup, and let us know if we can help with anything else!
"""
WRONG_ANSWER = "Your original total is $1,700. The discount is $180, so your final amount is $1,520."

app = FastAPI()
received: list[dict] = []


def key_for(scenario: str) -> str:
    return f"sk-mock-{scenario}-0123456789abcdef"


def _error(status: int, code: str | None, key: str) -> JSONResponse:
    # Real OpenAI errors echo part of the key. This echoes all of it, to test sanitisation.
    message = f"Upstream says no: Incorrect API key provided: {key}"
    return JSONResponse({"error": {"message": message, "type": code, "code": code}}, status)


@app.post("/v1/responses")
async def responses(request: Request):
    body = await request.json()
    key = request.headers["authorization"].removeprefix("Bearer ")
    received.append({"key": key, "body": body})
    scenario = key.removeprefix("sk-mock-").rsplit("-", 1)[0]
    match scenario:
        case "invalid":
            return _error(401, "invalid_api_key", key)
        case "forbidden":
            return _error(403, None, key)
        case "nomodel":
            return _error(404, "model_not_found", key)
        case "ratelimit":
            return _error(429, "rate_limit_exceeded", key)
        case "quota":
            return _error(429, "insufficient_quota", key)
        case "badrequest":
            return _error(400, "invalid_value", key)
        case "down":
            return _error(500, None, key)
        case "slow":
            await asyncio.sleep(30)
    return StreamingResponse(_events(scenario, body["model"], key), media_type="text/event-stream")


async def _events(scenario: str, model: str, key: str):
    sequence = 0

    def event(kind: str, **fields) -> str:
        nonlocal sequence
        sequence += 1
        data = json.dumps({"type": kind, "sequence_number": sequence, **fields})
        return f"event: {kind}\ndata: {data}\n\n"

    def response(status: str, **fields) -> dict:
        return {
            "id": "resp_mock", "object": "response", "created_at": time.time(), "model": model,
            "status": status, "output": [], "error": None, "incomplete_details": None,
            "usage": None, **fields,
        }

    usage = {
        "input_tokens": 92,
        "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
        "output_tokens": 312,
        "output_tokens_details": {"reasoning_tokens": 96},
        "total_tokens": 404,
    }
    demo = scenario.startswith("demo")
    yield event("response.created", response=response("in_progress"))
    await asyncio.sleep(0.9 if demo else 0.02)

    answer = WRONG_ANSWER if scenario.endswith("wrong") else GOOD_ANSWER
    size = 6
    pieces = [answer[i : i + size] for i in range(0, len(answer), size)]
    for index, piece in enumerate(pieces):
        yield event("response.output_text.delta", item_id="m", output_index=0, content_index=0, delta=piece, logprobs=[])
        await asyncio.sleep(0.02 if demo else 0.001)
        if index == 3:
            if scenario == "drop":
                return
            if scenario == "hang":
                await asyncio.sleep(30)
            if scenario == "midstream":
                yield event("error", code="rate_limit_exceeded", message=f"Limit for {key}", param=None)
                return
            if scenario == "failed":
                error = {"code": "server_error", "message": f"Failed for {key}"}
                yield event("response.failed", response=response("failed", error=error))
                return
            if scenario == "incomplete":
                details = {"reason": "max_output_tokens"}
                yield event("response.incomplete", response=response("incomplete", incomplete_details=details, usage=usage))
                return
    final_usage = None if scenario == "nousage" else usage
    yield event("response.completed", response=response("completed", usage=final_usage))


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def start_in_background() -> str:
    """Run the fake API on a free local port and return its base URL."""
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)
    return f"http://127.0.0.1:{port}/v1"
