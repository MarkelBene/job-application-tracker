"""Tests for the two LLM adapters, with fake SDK clients shaped like the real ones."""

from types import SimpleNamespace

import anthropic
import httpx2  # the HTTP library both SDKs are built on
import openai
import pytest

from job_application_tracker.llm import (
    AnthropicBackend,
    LLMError,
    OpenAICompatibleBackend,
    make_backend,
)
from job_application_tracker.models import EmailExtraction

ANSWER = EmailExtraction(
    email_type="confirmation",
    company="Acme",
    role=None,
    job_ref=None,
    next_step=None,
    deadline=None,
)
REQUEST = httpx2.Request("POST", "https://example.test")


def fake_anthropic(parsed=ANSWER, stop_reason="end_turn", error=None):
    def parse(**kwargs):
        if error:
            raise error
        fake.calls.append(kwargs)
        return SimpleNamespace(parsed_output=parsed, stop_reason=stop_reason)

    fake = SimpleNamespace(calls=[], messages=SimpleNamespace(parse=parse))
    return fake


def fake_openai(parsed=ANSWER, refusal=None, error=None):
    def parse(**kwargs):
        if error:
            raise error
        fake.calls.append(kwargs)
        message = SimpleNamespace(parsed=parsed, refusal=refusal)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    fake = SimpleNamespace(calls=[], chat=SimpleNamespace(completions=SimpleNamespace(parse=parse)))
    return fake


# --- Anthropic ------------------------------------------------------------------


def test_anthropic_sends_schema_and_returns_parsed_output():
    client = fake_anthropic()
    result = AnthropicBackend("claude-x", client=client).parse("sys", "email", EmailExtraction)

    assert result == ANSWER
    call = client.calls[0]
    assert call["model"] == "claude-x" and call["system"] == "sys"
    assert call["output_format"] is EmailExtraction


@pytest.mark.parametrize("stop_reason", ["max_tokens", "refusal"])
def test_anthropic_incomplete_answer_is_an_llm_error(stop_reason):
    backend = AnthropicBackend("m", client=fake_anthropic(parsed=None, stop_reason=stop_reason))
    with pytest.raises(LLMError):
        backend.parse("s", "u", EmailExtraction)


def test_anthropic_api_error_becomes_llm_error():
    error = anthropic.APIConnectionError(request=REQUEST)
    with pytest.raises(LLMError):
        AnthropicBackend("m", client=fake_anthropic(error=error)).parse("s", "u", EmailExtraction)


def test_anthropic_wrong_key_stops_the_program():
    response = httpx2.Response(401, request=REQUEST)
    error = anthropic.AuthenticationError("bad key", response=response, body=None)
    with pytest.raises(anthropic.AuthenticationError):
        AnthropicBackend("m", client=fake_anthropic(error=error)).parse("s", "u", EmailExtraction)


# --- OpenAI-compatible ----------------------------------------------------------


def test_openai_sends_system_message_and_schema():
    client = fake_openai()
    backend = OpenAICompatibleBackend("gpt-x", None, "key", client=client)

    assert backend.parse("sys", "email", EmailExtraction) == ANSWER
    call = client.calls[0]
    assert call["messages"][0] == {"role": "system", "content": "sys"}
    assert call["response_format"] is EmailExtraction


def test_openai_refusal_is_an_llm_error():
    backend = OpenAICompatibleBackend("m", None, "k", client=fake_openai(parsed=None, refusal="no"))
    with pytest.raises(LLMError):
        backend.parse("s", "u", EmailExtraction)


def test_openai_api_error_becomes_llm_error():
    backend = OpenAICompatibleBackend(
        "m", None, "k", client=fake_openai(error=openai.APIConnectionError(request=REQUEST))
    )
    with pytest.raises(LLMError):
        backend.parse("s", "u", EmailExtraction)


# --- Choosing a backend from .env settings --------------------------------------


def test_default_provider_is_claude_haiku(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    backend = make_backend("anthropic", "")
    assert isinstance(backend, AnthropicBackend) and backend.model == "claude-haiku-5-5"


def test_openai_compatible_with_local_base_url():
    backend = make_backend("openai_compatible", "local-model", "http://localhost:11434/v1")
    assert isinstance(backend, OpenAICompatibleBackend)
    assert str(backend.client.base_url).startswith("http://localhost:11434/v1")


def test_openai_compatible_needs_a_model_name():
    with pytest.raises(ValueError, match="LLM_MODEL"):
        make_backend("openai_compatible", "")


def test_unknown_provider_is_rejected():
    with pytest.raises(ValueError, match="Unknown LLM_PROVIDER"):
        make_backend("skynet", "model")
