from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ModelPricing:
    "Stadard-tier USD per 1M tokens (prompts <= 272k input tokens)."

    input_per_1m: float
    cached_input_per_1m: float
    output_per_1m: float
    long_context_threshold: int | None = None
    long_input_multiplier: float = 2.0
    long_output_multiplier: float = 1.5
    cache_write_multiplier: float = 1.25  # 30m cache write replaces uncached input rate


# Keep in sync with https://developers.openai.com/api/docs/pricing
MODEL_PRICING: dict[str, ModelPricing] = {
    # GPT-6 family (1.05M context, >272K triggers long-context pricing)
    "gpt-6.3-astra": ModelPricing(8.00, 0.40, 40.00, long_context_threshold=272_000),
    "gpt-6.2-astra": ModelPricing(8.00, 0.40, 40.00, long_context_threshold=272_000),
    "gpt-6-astra": ModelPricing(10.00, 1.00, 50.00, long_context_threshold=272_000),
    "gpt-6.2-sol": ModelPricing(2.00, 0.10, 10.00, long_context_threshold=272_000),
    "gpt-6.1-sol": ModelPricing(2.00, 0.10, 10.00, long_context_threshold=272_000),
    "gpt-6-sol": ModelPricing(2.00, 0.20, 10.00, long_context_threshold=272_000),
    "gpt-6.1-terra": ModelPricing(1.00, 0.05, 5.00, long_context_threshold=272_000),
    "gpt-6-luna": ModelPricing(0.10, 0.01, 0.50, long_context_threshold=272_000),
    # GPT-5 / GPT-4o family
    "gpt-5": ModelPricing(1.25, 0.125, 10.00),
    "gpt-5-mini": ModelPricing(0.25, 0.025, 2.00),
    "gpt-4o": ModelPricing(2.50, 1.25, 10.00),
    "gpt-4o-mini": ModelPricing(0.15, 0.075, 0.60),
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
