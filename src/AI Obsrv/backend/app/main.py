"""FastAPI application: serves the compiled website and the inference API on one port."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from pydantic import BaseModel, ConfigDict, SecretStr, field_validator
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import config
from .errors import InferenceError
from .inference import Inference
from .telemetry import Telemetry, configure_stdout_logging, create_otlp_telemetry

STATIC_DIR = Path(os.environ.get("STATIC_DIR", Path(__file__).parent.parent / "static"))

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
        "img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


class InferenceRequest(BaseModel):
    """The browser chooses a key and a model. Any other field, such as a prompt, is rejected."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    api_key: SecretStr
    model: str

    @field_validator("api_key")
    @classmethod
    def _plausible_key(cls, value: SecretStr) -> SecretStr:
        key = value.get_secret_value()
        allowed = key.isascii() and key.replace("-", "").replace("_", "").isalnum()
        if not (key.startswith("sk-") and 20 <= len(key) <= 512 and allowed):
            raise ValueError("invalid key format")
        return value

    @field_validator("model")
    @classmethod
    def _allowlisted_model(cls, value: str) -> str:
        if value not in config.MODELS:
            raise ValueError("model is not allowlisted")
        return value


VALIDATION_MESSAGES = {
    "api_key": "Enter a valid OpenAI API key. Keys start with sk-.",
    "model": "Choose one of the listed models.",
}


def error_response(
    http_status: int, error_type: str, message: str, summary: dict[str, Any] | None = None
) -> JSONResponse:
    body = {**(summary or {}), "error": {"type": error_type, "message": message}}
    return JSONResponse(body, http_status)


class HardeningMiddleware:
    """Security headers and a request size limit. Plain ASGI, so streaming is not buffered."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.update(SECURITY_HEADERS)
                immutable = scope["path"].startswith("/assets/") and message["status"] == 200
                headers["Cache-Control"] = (
                    "public, max-age=31536000, immutable" if immutable else "no-store"
                )
            await send(message)

        if scope["method"] == "POST":
            length = Headers(scope=scope).get("content-length", "")
            if not length.isdigit() or int(length) > config.MAX_BODY_BYTES:
                response = error_response(413, "invalid_request", "The request body is not acceptable.")
                await response(scope, receive, send_with_headers)
                return
        await self.app(scope, receive, send_with_headers)


class InferenceResponse(StreamingResponse):
    """Guarantees clean-up even if the browser disconnects before the first byte is sent."""

    def __init__(self, inference: Inference, on_close) -> None:
        super().__init__(
            inference.events(),
            media_type="text/event-stream",
            headers={"X-Accel-Buffering": "no"},  # Stops nginx from buffering the stream.
        )
        self._inference = inference
        self._on_close = on_close

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._on_close()
            await self._inference.close()


def create_app(telemetry: Telemetry | None = None) -> FastAPI:
    if telemetry is None:
        configure_stdout_logging()
        telemetry = create_otlp_telemetry()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        telemetry.log("application.started", "Application started", version=config.VERSION)
        yield
        telemetry.shutdown()

    app = FastAPI(
        title="AI Observability Lab",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(HardeningMiddleware)
    app.state.active_requests = 0

    @app.exception_handler(RequestValidationError)
    async def on_validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
        # FastAPI's default handler echoes the submitted values, which include the API key.
        fields = {str(item["loc"][-1]) for item in error.errors()}
        message = next(
            (text for field, text in VALIDATION_MESSAGES.items() if field in fields),
            "The request may contain only an API key and a model.",
        )
        return error_response(422, "invalid_input", message)

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/config")
    async def public_config() -> dict:
        return {
            "prompt": config.PROMPT,
            "default_model": config.DEFAULT_MODEL,
            "models": [
                {
                    "id": model.id,
                    "label": model.label,
                    "description": model.description,
                    "input_price": model.input_price,
                    "output_price": model.output_price,
                }
                for model in config.MODELS.values()
            ],
            "pricing": {
                "source": config.PRICING_SOURCE,
                "verified_on": config.PRICING_VERIFIED_ON,
            },
        }

    @app.post("/api/inference")
    async def run_inference(body: InferenceRequest, request: Request):
        # Browsers always send this header, and scripts on other sites cannot change it.
        if request.headers.get("sec-fetch-site", "same-origin") not in ("same-origin", "none"):
            return error_response(403, "cross_origin", "Cross-origin requests are not allowed.")
        if app.state.active_requests >= config.MAX_CONCURRENT_REQUESTS:
            return error_response(503, "busy", "The lab is handling too many requests. Try again shortly.")

        app.state.active_requests += 1

        def release() -> None:
            app.state.active_requests -= 1

        try:
            inference = Inference(
                telemetry, config.MODELS[body.model], body.api_key.get_secret_value()
            )
        except BaseException:
            release()
            raise
        try:
            await inference.open()
        except BaseException as error:
            release()
            await inference.close()
            if isinstance(error, InferenceError):
                return error_response(
                    error.http_status, error.type, error.message, inference.summary
                )
            raise
        return InferenceResponse(inference, release)

    if STATIC_DIR.is_dir():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="website")

    # Only inference requests are traced: health checks and static files would be noise.
    # Header capture is switched off explicitly, whatever the environment says.
    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=telemetry.tracer_provider,
        meter_provider=telemetry.meter_provider,
        excluded_urls=r"^(?!.*/api/inference$)",
        exclude_spans=["receive", "send"],
        http_capture_headers_server_request=[],
        http_capture_headers_server_response=[],
    )
    return app
