"""Fixed workload definition: prompt, limits and the model allowlist."""

import json
from dataclasses import dataclass
from pathlib import Path

VERSION = "1.0.0"

# The only upstream destination. Passed explicitly so OPENAI_BASE_URL cannot redirect API keys.
OPENAI_BASE_URL = "https://api.openai.com/v1"

PROMPT = (
    "You are a customer service assistant for an online electronics retailer. "
    "A customer has purchased a laptop for $1,200, a monitor for $350 and a keyboard for $150. "
    "The customer is eligible for a 10% discount on the total purchase. "
    "Calculate the original total, the discount amount and the final amount payable. "
    "Provide a friendly customer-facing summary explaining the calculation."
)

# Reasoning tokens count towards this limit, so it is larger than the visible answer needs.
MAX_OUTPUT_TOKENS = 2048
CONNECT_TIMEOUT_S = 10.0
READ_TIMEOUT_S = 60.0
TOTAL_TIMEOUT_S = 120.0
MAX_CONCURRENT_REQUESTS = 8
MAX_BODY_BYTES = 4096


@dataclass(frozen=True)
class Model:
    id: str
    label: str
    description: str
    reasoning_effort: str
    input_price: float
    cached_input_price: float
    cache_write_price: float
    output_price: float


_catalog = json.loads((Path(__file__).parent / "model_catalog.json").read_text())

PRICING_SOURCE: str = _catalog["source"]
PRICING_VERIFIED_ON: str = _catalog["verified_on"]
DEFAULT_MODEL: str = _catalog["default_model"]
MODELS: dict[str, Model] = {
    model_id: Model(
        id=model_id,
        label=entry["label"],
        description=entry["description"],
        reasoning_effort=entry["reasoning_effort"],
        input_price=entry["usd_per_million_tokens"]["input"],
        cached_input_price=entry["usd_per_million_tokens"]["cached_input"],
        cache_write_price=entry["usd_per_million_tokens"]["cache_write"],
        output_price=entry["usd_per_million_tokens"]["output"],
    )
    for model_id, entry in _catalog["models"].items()
}
