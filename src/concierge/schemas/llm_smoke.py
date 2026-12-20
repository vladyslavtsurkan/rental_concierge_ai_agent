"""Result of the "smoke-llm" use case."""

from pydantic import BaseModel


class TokenUsage(BaseModel):
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    reasoning_tokens: int | None
    cost_usd: float | None  # None when the model has no entry in the price table


class SmokeLLMResult(BaseModel):
    text: str
    run_id: str
    usage: TokenUsage | None  # None when the provider returned no usage metadata
