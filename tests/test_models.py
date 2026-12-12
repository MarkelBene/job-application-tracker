"""Tests for the data model: what counts as a valid LLM answer, and status order."""

from datetime import date

import pytest
from pydantic import ValidationError

from job_application_tracker.models import EmailExtraction, EmailType, Status

VALID = {
    "email_type": "assessment",
    "company": "Acme",
    "role": "Product Intern",
    "job_ref": "R123",
    "next_step": "Complete online test",
    "deadline": "2026-12-20",
}


def test_valid_llm_json_is_parsed_into_python_types():
    extraction = EmailExtraction.model_validate_json(
        '{"email_type": "assessment", "company": "Acme", "role": "Product Intern", '
        '"job_ref": "R123", "next_step": "Complete online test", "deadline": "2026-12-20"}'
    )
    assert extraction.email_type is EmailType.ASSESSMENT
    assert extraction.deadline == date(2026, 12, 20)
    assert extraction.implied_status is Status.ASSESSMENT


def test_nulls_are_allowed_for_optional_facts():
    data = {**VALID, "role": None, "job_ref": None, "next_step": None, "deadline": None}
    assert EmailExtraction.model_validate(data).role is None


@pytest.mark.parametrize(
    "bad",
    [
        {**VALID, "email_type": "maybe"},  # not one of the allowed types
        {**VALID, "deadline": "next Friday"},  # not a date
        {**VALID, "salary": "50k"},  # unknown key
        {k: v for k, v in VALID.items() if k != "company"},  # missing key
    ],
)
def test_invalid_llm_answers_are_rejected(bad):
    with pytest.raises(ValidationError):
        EmailExtraction.model_validate(bad)


def test_status_ranks_follow_the_pipeline():
    ranks = [s.rank for s in (Status.APPLIED, Status.ASSESSMENT, Status.INTERVIEW, Status.OFFER)]
    assert ranks == sorted(ranks)
    assert Status.REJECTED.rank == max(s.rank for s in Status)


def test_other_and_not_job_do_not_change_status():
    for email_type in (EmailType.OTHER, EmailType.NOT_JOB):
        assert EmailExtraction(**{**VALID, "email_type": email_type}).implied_status is None


def test_schema_contains_field_descriptions_for_the_llm():
    schema = EmailExtraction.model_json_schema()
    assert "recruiting platform" in schema["properties"]["company"]["description"]
