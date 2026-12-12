"""Tests for the extraction step, using a fake backend (no API key, no cost)."""

import pytest

from job_application_tracker.extraction import (
    MAX_BODY_CHARS,
    SYSTEM_PROMPT,
    ExtractionError,
    build_user_message,
    clean,
    extract,
)
from job_application_tracker.models import EmailExtraction, EmailType


def make(**overrides) -> EmailExtraction:
    data = {
        "email_type": "rejection",
        "company": "Acme",
        "role": "Product Intern",
        "job_ref": None,
        "next_step": None,
        "deadline": None,
    }
    return EmailExtraction.model_validate({**data, **overrides})


class FakeBackend:
    """Satisfies the LLMBackend interface and records what it was asked."""

    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.calls = answer, error, []

    def parse(self, system, user, schema):
        self.calls.append((system, user, schema))
        if self.error:
            raise self.error
        return self.answer


def test_extract_sends_prompt_email_and_schema_and_cleans_result():
    backend = FakeBackend(make(company="  Acme  "))
    result = extract(backend, "jobs@acme.com", "Update", "2026-12-01", "Body text")

    system, user, schema = backend.calls[0]
    assert system == SYSTEM_PROMPT and schema is EmailExtraction
    assert "Subject: Update" in user and "Body text" in user
    assert result.company == "Acme"


def test_extract_passes_backend_errors_through():
    with pytest.raises(ExtractionError):
        extract(FakeBackend(error=ExtractionError("nope")), "s", "subj", "d", "b")


def test_clean_removes_platform_as_company():
    assert clean(make(company="Workday")).company is None


def test_clean_turns_empty_strings_into_null():
    assert clean(make(role="   ")).role is None


def test_clean_wipes_facts_from_not_job_emails():
    result = clean(make(email_type="not_job", company="UCD", next_step="Pay the fee"))
    assert result.email_type is EmailType.NOT_JOB
    assert (result.company, result.next_step) == (None, None)


def test_long_bodies_are_truncated():
    message = build_user_message("s", "subj", "d", "x" * (MAX_BODY_CHARS + 500))
    assert message.count("x") == MAX_BODY_CHARS
