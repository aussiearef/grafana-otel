"""Maps upstream failures to bounded error types and safe, user-facing messages.

Upstream error text is never forwarded or logged: OpenAI echoes part of the API key in it.
"""

import asyncio
from dataclasses import dataclass

import openai


@dataclass
class InferenceError(Exception):
    type: str

    @property
    def http_status(self) -> int:
        return _ERRORS[self.type][0]

    @property
    def message(self) -> str:
        return _ERRORS[self.type][1]


_ERRORS: dict[str, tuple[int, str]] = {
    "authentication_error": (401, "OpenAI rejected this API key. Check that it is complete, active and not revoked."),
    "permission_denied": (403, "This API key is not allowed to make this request. Check the project's permissions."),
    "model_not_found": (404, "This API key's project does not have access to the selected model. Try another model."),
    "rate_limit_exceeded": (429, "OpenAI's rate limit was reached. Wait a moment, then try again."),
    "insufficient_quota": (429, "This OpenAI project has no remaining quota. Check its billing and usage limits."),
    "invalid_request": (502, "OpenAI did not accept the request for this model. Try another model."),
    "timeout": (504, "OpenAI did not respond in time. Try again."),
    "connection_error": (502, "The backend could not reach OpenAI. Check its network connection, then try again."),
    "server_error": (502, "OpenAI reported a problem on its side. Try again shortly."),
    "max_output_tokens": (502, "The response reached the output token limit before it was finished."),
    "content_filter": (502, "OpenAI's content filter stopped the response before it was finished."),
    "internal_error": (500, "The backend hit an unexpected error. Check the container logs."),
    "cancelled": (499, "The request was cancelled before it finished."),
}
ERROR_TYPES = tuple(_ERRORS)
RATE_LIMIT_TYPES = frozenset({"rate_limit_exceeded", "insufficient_quota"})


def outcome_for(error_type: str | None) -> str:
    if error_type is None:
        return "success"
    return "cancelled" if error_type == "cancelled" else "error"


def error_type_for_code(code: str | None) -> str:
    """Classify an error reported inside the event stream."""
    if code in RATE_LIMIT_TYPES:
        return code
    if code == "invalid_prompt":
        return "invalid_request"
    return "server_error"


def classify(error: BaseException) -> InferenceError:
    match error:
        case InferenceError():
            return error
        case openai.APITimeoutError() | TimeoutError() | asyncio.TimeoutError():
            return InferenceError("timeout")
        case openai.APIConnectionError():
            return InferenceError("connection_error")
        case openai.AuthenticationError():
            return InferenceError("authentication_error")
        case openai.PermissionDeniedError():
            return InferenceError("permission_denied")
        case openai.NotFoundError():
            return InferenceError("model_not_found")
        case openai.RateLimitError(code="insufficient_quota"):
            return InferenceError("insufficient_quota")
        case openai.RateLimitError():
            return InferenceError("rate_limit_exceeded")
        case openai.InternalServerError():
            return InferenceError("server_error")
        case openai.APIStatusError():
            return InferenceError("invalid_request")
        case openai.APIError():
            return InferenceError(error_type_for_code(error.code))
        case _:
            return InferenceError("internal_error")
