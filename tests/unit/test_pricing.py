"""Price table and cost estimate."""

import pytest
from pydantic import ValidationError

from concierge.pricing import MODEL_PRICING, ModelPricing, estimate_cost_usd

USAGE = {"input_tokens": 100_000, "output_tokens": 100_000}  # below the long-context threshold


def test_the_table_is_valid_and_frozen():
    assert all(isinstance(price, ModelPricing) for price in MODEL_PRICING.values())
    with pytest.raises(ValidationError):
        MODEL_PRICING["gpt-6-luna"].input_per_1m = 0.0  # type: ignore[misc]


@pytest.mark.parametrize(
    "bad",
    [{"input_per_1m": -1}, {"output_per_1m": -0.1}, {"long_input_multiplier": 0},
     {"long_context_threshold": 0}],
)  # fmt: skip
def test_a_negative_price_or_a_zero_multiplier_is_rejected(bad):
    fields = {"input_per_1m": 1, "cached_input_per_1m": 0.1, "output_per_1m": 2} | bad
    with pytest.raises(ValidationError):
        ModelPricing(**fields)


def test_cost_of_a_known_model():
    assert estimate_cost_usd("gpt-6-luna", USAGE) == pytest.approx(0.01 + 0.05)


def test_a_dated_model_name_uses_the_price_of_its_prefix():
    assert estimate_cost_usd("gpt-6-luna-2026-01-01", USAGE) == pytest.approx(0.06)


def test_an_unknown_model_has_no_cost():
    assert estimate_cost_usd("not-a-model", USAGE) is None


def test_cached_tokens_are_cheaper_than_uncached_ones():
    usage = USAGE | {"input_token_details": {"cache_read": 100_000}}
    assert estimate_cost_usd("gpt-6-luna", usage) == pytest.approx(0.001 + 0.05)


def test_long_prompts_cost_more_per_token():
    usage = {"input_tokens": 300_000, "output_tokens": 10_000}
    assert estimate_cost_usd("gpt-6-luna", usage) == pytest.approx(0.06 + 0.0075)


def test_a_cheaper_service_tier_scales_the_cost():
    assert estimate_cost_usd("gpt-6-luna", USAGE, service_tier="batch") == pytest.approx(0.03)


def test_embedding_cost_is_input_tokens_only():
    from concierge.pricing import estimate_embedding_cost_usd

    assert estimate_embedding_cost_usd("text-embedding-3-small", 1_000_000) == 0.02
    assert estimate_embedding_cost_usd("unknown-embedder", 10) is None
