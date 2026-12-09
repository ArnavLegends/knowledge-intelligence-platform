"""OpenAI adapter for the language model gateway."""

from openai import OpenAI

from app.core.exceptions import LLMProviderError
from app.core.logging import get_logger
from app.core.provider_errors import provider_error
from app.services.llm.base import LLMProvider
from app.services.llm.models import LLMRequest, LLMResponse, LLMUsage

logger = get_logger("app.services.llm.providers.openai")


class OpenAIProvider(LLMProvider):
    """Invokes OpenAI chat completions and returns normalized results."""

    def __init__(
        self,
        api_key: str,
        model: str,
        client: object | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        if not api_key and client is None:
            raise LLMProviderError("LLM API key is not configured.")
        self._model = model
        self._client = client or OpenAI(
            api_key=api_key,
            timeout=timeout_seconds,
            max_retries=1,
        )

    @property
    def name(self) -> str:
        return "openai"

    def generate(self, request: LLMRequest) -> LLMResponse:
        payload = self._to_openai_payload(request)

        try:
            completion = self._client.chat.completions.create(**payload)
        except LLMProviderError:
            raise
        except Exception as exc:
            logger.warning("OpenAI provider request failed (%s)", type(exc).__name__)
            raise provider_error(exc) from None

        if not completion.choices:
            raise LLMProviderError("Language model provider returned no choices.")

        choice = completion.choices[0]
        content = getattr(choice.message, "content", None) or ""
        if getattr(choice, "finish_reason", None) == "content_filter":
            raise LLMProviderError(
                "The model could not return a response under its content policy.",
                code="provider_safety_restriction",
            )

        usage = None
        if completion.usage is not None:
            usage = LLMUsage(
                prompt_tokens=getattr(completion.usage, "prompt_tokens", None),
                completion_tokens=getattr(completion.usage, "completion_tokens", None),
                total_tokens=getattr(completion.usage, "total_tokens", None),
            )

        return LLMResponse(
            content=content,
            model=completion.model or str(payload["model"]),
            provider=self.name,
            usage=usage,
            finish_reason=getattr(choice, "finish_reason", None),
        )

    def _to_openai_payload(self, request: LLMRequest) -> dict[str, object]:
        """Translate the internal request into OpenAI chat-completion arguments."""
        payload: dict[str, object] = {
            "model": request.model or self._model,
            "messages": [
                {"role": message.role, "content": message.content}
                for message in request.messages
            ],
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.max_output_tokens is not None:
            payload["max_tokens"] = request.max_output_tokens
        return payload
