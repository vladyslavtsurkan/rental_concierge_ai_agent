"""The "smoke-llm" use case: one traced model call with token counts and an estimated cost."""

from langchain_core.messages import AIMessage
from langchain_core.tracers.context import collect_runs
from langchain_core.tracers.langchain import wait_for_all_tracers
from langchain_openai import ChatOpenAI

from concierge.constants import AGENT_EFFORT_LEVEL, AGENT_MODEL
from concierge.pricing import estimate_cost_usd
from concierge.schemas import SmokeLLMResult, TokenUsage
from concierge.settings import ModelConfig, get_settings
from concierge.tracing import enable_tracing


class TracingDisabledError(RuntimeError):
    """Tracing is off, so the call would be untraced and unpriced. We refuse to make it."""


class OutputTruncatedError(RuntimeError):
    """The model stopped at the output-token limit: the text is empty or cut off."""


class SmokeLLMService:
    """One call to the model, traced in LangSmith and priced.

    The model is built inside `run()`, not in `__init__`, so creating the service never needs
    an API key and a missing key fails only the call that needs it.
    """

    def __init__(
        self, *, timeout: float = 30.0, max_retries: int = 2, max_output_tokens: int = 1000
    ) -> None:
        self._timeout = timeout
        self._max_retries = max_retries
        self._max_output_tokens = max_output_tokens  # reasoning tokens count against it

    def run(self, prompt: str) -> SmokeLLMResult:
        if not enable_tracing():
            raise TracingDisabledError(
                "Tracing is not available. We need to enable it before going further"
            )

        model = self._build_model()

        try:
            with collect_runs() as cb:
                response = model.invoke(prompt)
                run_id = cb.traced_runs[0].id if cb.traced_runs else "N/A"

            text = self._extract_text(response)
            usage = self._extract_usage(response)
        finally:
            wait_for_all_tracers()

        if response.response_metadata.get("status") == "incomplete":
            raise OutputTruncatedError(
                f"The model stopped at the output limit of {self._max_output_tokens} tokens "
                "(reasoning counts). The call was billed; raise the limit."
            )

        return SmokeLLMResult(text=text, run_id=str(run_id), usage=usage)

    def _build_model(self) -> ChatOpenAI:
        settings = get_settings(ModelConfig)
        return ChatOpenAI(
            model=AGENT_MODEL,
            reasoning_effort=AGENT_EFFORT_LEVEL,
            api_key=settings.api_key,
            use_responses_api=True,
            max_tokens=self._max_output_tokens,
            timeout=self._timeout,
            max_retries=self._max_retries,
        )

    @staticmethod
    def _extract_text(response: AIMessage) -> str:
        # With the Responses API, `content` is a list of blocks, not a string.
        return "".join(
            block["text"]
            for block in response.content
            if isinstance(block, dict) and block.get("type") == "text"
        )

    @staticmethod
    def _extract_usage(response: AIMessage) -> TokenUsage | None:
        if not response.usage_metadata:
            return None
        input_tokens = response.usage_metadata.get("input_tokens")
        output_tokens = response.usage_metadata.get("output_tokens")
        total_tokens = response.usage_metadata.get("total_tokens")
        reasoning = response.usage_metadata.get("output_token_details", {}).get("reasoning")

        model_name = response.response_metadata.get("model_name", AGENT_MODEL)
        service_tier = response.response_metadata.get("service_tier") or "standard"
        cost = estimate_cost_usd(model_name, response.usage_metadata, service_tier=service_tier)
        return TokenUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            reasoning_tokens=reasoning,
            cost_usd=cost,
        )
