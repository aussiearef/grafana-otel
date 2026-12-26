"""Token usage extraction and cost estimation.

`None` always means "OpenAI did not report this", which is different from zero.
"""

from dataclasses import dataclass
from typing import Any

from .config import Model


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cached_input_tokens: int | None
    cache_write_tokens: int | None
    reasoning_tokens: int | None


def extract_usage(raw: Any) -> Usage | None:
    """Read the `usage` object of an OpenAI response."""
    input_tokens = getattr(raw, "input_tokens", None)
    output_tokens = getattr(raw, "output_tokens", None)
    if input_tokens is None or output_tokens is None:
        return None
    input_details = getattr(raw, "input_tokens_details", None)
    output_details = getattr(raw, "output_tokens_details", None)
    total_tokens = getattr(raw, "total_tokens", None)
    return Usage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=input_tokens + output_tokens if total_tokens is None else total_tokens,
        cached_input_tokens=getattr(input_details, "cached_tokens", None),
        cache_write_tokens=getattr(input_details, "cache_write_tokens", None),
        reasoning_tokens=getattr(output_details, "reasoning_tokens", None),
    )


def estimate_cost_usd(usage: Usage, model: Model) -> float:
    """Price each input token once (uncached, cached or cache-write) plus all output tokens.

    Reasoning tokens are already part of `output_tokens` and are billed at the output rate.
    """
    cached = usage.cached_input_tokens or 0
    written = usage.cache_write_tokens or 0
    uncached = max(usage.input_tokens - cached - written, 0)
    return (
        uncached * model.input_price
        + cached * model.cached_input_price
        + written * model.cache_write_price
        + usage.output_tokens * model.output_price
    ) / 1_000_000


def output_throughput(
    usage: Usage | None, first_output_at: float | None, last_output_at: float | None
) -> float | None:
    """Visible output tokens per second between the first and the last streamed text.

    Reasoning tokens are excluded because they are generated before the first visible token.
    The first token opens the window, so it is not counted as generated within it.
    """
    if usage is None or first_output_at is None or last_output_at is None:
        return None
    tokens = usage.output_tokens - (usage.reasoning_tokens or 0) - 1
    window = last_output_at - first_output_at
    if tokens < 1 or window < 0.01:
        return None
    return tokens / window
