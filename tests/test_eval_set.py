"""Checks on the evaluation test set itself, and on field-level scoring."""

import json
from datetime import date
from pathlib import Path

import pytest

from job_application_tracker.cli import run_evaluation
from job_application_tracker.evaluation import FIELDS, compare, same_text, score_fields
from job_application_tracker.models import EmailExtraction, EmailType

CASES_PATH = Path(__file__).parent / "fixtures" / "eval_emails.jsonl"
CASES = [json.loads(line) for line in CASES_PATH.read_text(encoding="utf-8").splitlines()]


def as_extraction(expected: dict) -> EmailExtraction:
    """The 'perfect' answer for a case, as the LLM would return it."""
    return EmailExtraction(
        email_type=expected["email_type"],
        company=expected["company"],
        role=expected["role"],
        job_ref=expected["job_ref"],
        next_step="Do something" if expected["has_next_step"] else None,
        deadline=expected["deadline"],
    )


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_every_case_is_well_formed(case):
    assert set(case["email"]) == {"sender", "subject", "date", "body"}
    as_extraction(case["expected"])  # raises if a type or date is invalid


def test_set_covers_every_email_type():
    assert {c["expected"]["email_type"] for c in CASES} == {t.value for t in EmailType}


def test_case_names_are_unique():
    assert len({c["name"] for c in CASES}) == len(CASES)


def test_same_text_ignores_case_and_punctuation():
    assert same_text("Praktikant (m/w/d)", "praktikant m/w/d", lenient=False)
    assert same_text("Vela Assicurazioni", "Vela", lenient=True)
    assert not same_text("Vela Assicurazioni", "Vela", lenient=False)
    assert same_text(None, None, lenient=True)
    assert not same_text(None, "Acme", lenient=True)


def test_compare_flags_only_the_wrong_fields():
    expected = CASES[0]["expected"]
    answer = as_extraction(expected).model_copy(update={"deadline": date(2027, 1, 1)})
    result = compare(expected, answer)
    assert [name for name, ok in result.items() if not ok] == ["deadline"]


def test_score_fields_counts_fully_correct_cases():
    all_right = dict.fromkeys(FIELDS, True)
    one_wrong = {**all_right, "role": False}
    scores = score_fields([all_right, one_wrong])
    assert scores.cases == 2 and scores.fully_correct == 1
    assert scores.accuracy("role") == 0.5 and scores.accuracy("company") == 1.0


class PerfectBackend:
    """Returns the expected answer for whichever case it is asked about."""

    model = "perfect-fake"

    def parse(self, system, user, schema):
        case = next(c for c in CASES if c["email"]["body"][:200] in user)
        return as_extraction(case["expected"])


def test_a_perfect_model_scores_100_percent(capsys):
    run_evaluation(PerfectBackend(), CASES)
    assert "all fields     100.0%" in capsys.readouterr().out
