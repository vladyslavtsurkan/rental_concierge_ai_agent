from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ModelPricing(BaseModel):
    """Standard-tier USD per 1M tokens (prompts up to the long-context threshold)."""

    model_config = ConfigDict(frozen=True)

    input_per_1m: float = Field(ge=0)
    cached_input_per_1m: float = Field(ge=0)
    output_per_1m: float = Field(ge=0)
    long_context_threshold: int | None = Field(default=None, gt=0)
    long_input_multiplier: float = Field(default=2.0, gt=0)
    long_output_multiplier: float = Field(default=1.5, gt=0)
    cache_write_multiplier: float = Field(default=1.25, gt=0)  # replaces the uncached input rate


def _price(
    input_per_1m: float, cached: float, output_per_1m: float, long_context: int | None = None
) -> ModelPricing:
    return ModelPricing(
        input_per_1m=input_per_1m,
        cached_input_per_1m=cached,
        output_per_1m=output_per_1m,
        long_context_threshold=long_context,
    )


_LONG = 272_000  # prompts above this many input tokens use long-context pricing

# Keep in sync with https://developers.openai.com/api/docs/pricing
MODEL_PRICING: dict[str, ModelPricing] = {
    "gpt-6.3-astra": _price(8.00, 0.40, 40.00, _LONG),
    "gpt-6.2-astra": _price(8.00, 0.40, 40.00, _LONG),
    "gpt-6-astra": _price(10.00, 1.00, 50.00, _LONG),
    "gpt-6.2-sol": _price(2.00, 0.10, 10.00, _LONG),
    "gpt-6.1-sol": _price(2.00, 0.10, 10.00, _LONG),
    "gpt-6-sol": _price(2.00, 0.20, 10.00, _LONG),
    "gpt-6.1-terra": _price(1.00, 0.05, 5.00, _LONG),
    "gpt-6-luna": _price(0.10, 0.01, 0.50, _LONG),
    "gpt-5": _price(1.25, 0.125, 10.00),
    "gpt-5-mini": _price(0.25, 0.025, 2.00),
    "gpt-4o": _price(2.50, 1.25, 10.00),
    "gpt-4o-mini": _price(0.15, 0.075, 0.60),
}

# USD per 1M input tokens; embeddings have no output tokens.
EMBEDDING_PRICING: dict[str, float] = {
    "text-embedding-3-small": 0.02,
    "text-embedding-3-large": 0.13,
}

TIER_MULTIPLIERS: dict[str, float] = {
    "default": 1.0,
    "standard": 1.0,
    "batch": 0.5,
    "flex": 0.5,
    "fast": 2.0,
}


def _resolve_pricing(model_name: str) -> ModelPricing | None:
    if model_name in MODEL_PRICING:
        return MODEL_PRICING[model_name]

    for prefix in sorted(MODEL_PRICING, key=len, reverse=True):
        if model_name.startswith(f"{prefix}-"):
            return MODEL_PRICING[prefix]

    return None


def estimate_cost_usd(
    model_name: str,
    usage: dict[str, Any],
    service_tier: str = "standard",
) -> float | None:
    """Estimate request cost in USD from LangChain's response.usage_metadata."""
    pricing = _resolve_pricing(model_name)
    if pricing is None:
        return None

    input_tokens = usage.get("input_tokens", 0)
    output_tokens = usage.get("output_tokens", 0)
    input_details = usage.get("input_token_details", {})
    cached_tokens = input_details.get("cache_read", 0)
    cache_write_tokens = input_details.get("cache_creation", 0)

    # input_tokens includes both cached reads and cache writes
    uncached_input_tokens = max(input_tokens - cached_tokens - cache_write_tokens, 0)

    is_long = (
        pricing.long_context_threshold is not None and input_tokens > pricing.long_context_threshold
    )
    in_mult = pricing.long_input_multiplier if is_long else 1.0
    out_mult = pricing.long_output_multiplier if is_long else 1.0
    tier_mult = TIER_MULTIPLIERS.get(service_tier.lower(), 1.0)

    cost = (
        uncached_input_tokens * pricing.input_per_1m * in_mult
        + cache_write_tokens * pricing.input_per_1m * pricing.cache_write_multiplier * in_mult
        + cached_tokens * pricing.cached_input_per_1m * in_mult
        + output_tokens * pricing.output_per_1m * out_mult
    ) / 1_000_000

    return cost * tier_mult


def estimate_embedding_cost_usd(model_name: str, tokens: int) -> float | None:
    """USD for embedding `tokens` input tokens; None when the model is not in the table."""
    price = EMBEDDING_PRICING.get(model_name)
    return None if price is None else tokens * price / 1_000_000
