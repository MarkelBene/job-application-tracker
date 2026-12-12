"""LLM backends: one small interface, one adapter per API style.

The rest of the program only knows `LLMBackend.parse(system, user, schema)`:
"here are instructions and an email, give me back a validated `schema` object".
Which company answers is decided in `.env` (see `make_backend`):

    anthropic          -> Claude, via Anthropic's own API.
    openai_compatible  -> any API that copies OpenAI's format: OpenAI, Google Gemini,
                          Groq, Mistral, or a local model with Ollama (nothing leaves
                          your computer). Pick one with LLM_BASE_URL.

Both adapters turn every "no usable answer" situation into `LLMError`, so callers
handle one exception type whatever the provider. A wrong API key is NOT turned into
`LLMError`: it should stop the program instead of failing every email one by one.
"""

from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

MAX_TOKENS = 2048
RETRIES = 5  # both SDKs retry rate limits and server errors with exponential backoff


class LLMError(Exception):
    """The model was reached but did not return a usable answer for this input."""


class LLMBackend(Protocol):
    """Anything with this method can be used as a backend (including fakes in tests)."""

    def parse(self, system: str, user: str, schema: type[T]) -> T: ...


class AnthropicBackend:
    """Claude through `messages.parse`, which enforces `schema` as structured output."""

    def __init__(self, model: str, client=None):
        import anthropic

        self._sdk = anthropic
        self.model = model
        # Reads ANTHROPIC_API_KEY from the environment.
        self.client = client or anthropic.Anthropic(max_retries=RETRIES)

    def parse(self, system: str, user: str, schema: type[T]) -> T:
        try:
            response = self.client.messages.parse(
                model=self.model,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_format=schema,
            )
        except self._sdk.AuthenticationError:
            raise
        except self._sdk.APIError as error:
            raise LLMError(f"Anthropic API error: {error}") from error

        if response.stop_reason != "end_turn" or response.parsed_output is None:
            raise LLMError(f"No valid answer (stop_reason={response.stop_reason!r})")
        return response.parsed_output


class OpenAICompatibleBackend:
    """Any OpenAI-style API through `chat.completions.parse` (JSON-schema structured output)."""

    def __init__(self, model: str, base_url: str | None, api_key: str | None, client=None):
        import openai

        self._sdk = openai
        self.model = model
        # base_url=None means OpenAI itself. Local servers like Ollama accept any key.
        self.client = client or openai.OpenAI(
            base_url=base_url, api_key=api_key or "not-needed", max_retries=RETRIES
        )

    def parse(self, system: str, user: str, schema: type[T]) -> T:
        try:
            completion = self.client.chat.completions.parse(
                model=self.model,
                max_tokens=MAX_TOKENS,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                response_format=schema,
            )
        except self._sdk.AuthenticationError:
            raise
        except self._sdk.OpenAIError as error:  # API errors, cut-off and filtered answers
            raise LLMError(f"OpenAI-compatible API error: {error}") from error

        message = completion.choices[0].message
        if message.refusal or message.parsed is None:
            raise LLMError(f"No valid answer (refusal={message.refusal!r})")
        return message.parsed


DEFAULT_MODELS = {"anthropic": "claude-haiku-5-5"}


def make_backend(provider: str, model: str, base_url: str = "", api_key: str = "") -> LLMBackend:
    """Build the backend chosen in `.env`."""
    provider = provider.strip().lower()
    model = model or DEFAULT_MODELS.get(provider, "")
    if not model:
        raise ValueError(f"Set LLM_MODEL in .env: there is no default model for {provider!r}.")

    if provider == "anthropic":
        return AnthropicBackend(model)
    if provider == "openai_compatible":
        return OpenAICompatibleBackend(model, base_url or None, api_key or None)
    raise ValueError(f"Unknown LLM_PROVIDER {provider!r}: use 'anthropic' or 'openai_compatible'.")
