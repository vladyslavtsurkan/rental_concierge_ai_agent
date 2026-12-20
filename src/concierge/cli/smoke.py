from typing import Annotated

import typer

from concierge.services.llm_smoke import SmokeLLMService

from .errors import handle_errors


@handle_errors
def smoke_llm(prompt: Annotated[str, typer.Option(help="User's prompt")]) -> None:
    """Smoke test"""
    result = SmokeLLMService().run(prompt)
    typer.echo(result.text)
    if result.usage:
        usage = result.usage
        cost = "unknown" if usage.cost_usd is None else f"${usage.cost_usd:.6f}"
        typer.echo(
            f"[RUN ID: {result.run_id}] Input: {usage.input_tokens} | "
            f"Output: {usage.output_tokens} | Total: {usage.total_tokens} | "
            f"Reasoning: {usage.reasoning_tokens} | Cost: {cost}"
        )
