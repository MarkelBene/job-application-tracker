"""Tests for the status rules and merging."""

from datetime import date

import pytest

from job_application_tracker.merging import advance, merge
from job_application_tracker.models import Application, EmailExtraction, Status


def dec(day: int) -> date:
    """A day in December 2026, to keep the tests short."""
    return date(2026, 12, day)


def email(email_type, role="Product Intern", job_ref=None, next_step=None, deadline=None):
    return EmailExtraction(
        email_type=email_type, company="Acme", role=role, job_ref=job_ref,
        next_step=next_step, deadline=deadline,
    )  # fmt: skip


def existing(**changes):
    fields = {"id": 1, "company": "Acme", "role": "Product Intern", "applied_on": dec(1),
              "last_update": dec(1)}  # fmt: skip
    return Application(**(fields | changes))


# --- Status only moves forward -------------------------------------------------------

ORDER = list(Status)


@pytest.mark.parametrize("current", ORDER)
@pytest.mark.parametrize("new", [*ORDER, None])
def test_status_never_moves_backwards(current, new):
    """Every combination: the result is whichever ranks higher (None = no news)."""
    result = advance(current, new)
    expected = current if new is None else max(current, new, key=lambda s: s.rank)
    assert result is expected


def test_rejected_is_final():
    assert advance(Status.REJECTED, Status.INTERVIEW) is Status.REJECTED


def test_late_confirmation_does_not_undo_an_interview():
    app = merge(existing(status=Status.INTERVIEW), email("confirmation"), dec(2))
    assert app.status is Status.INTERVIEW


# --- Creating an application ---------------------------------------------------------


def test_confirmation_starts_an_application():
    app = merge(None, email("confirmation", job_ref="R1"), dec(3))
    assert (app.company, app.role, app.job_ref) == ("Acme", "Product Intern", "R1")
    assert (app.status, app.applied_on, app.last_update) == (Status.APPLIED, dec(3), dec(3))
    assert app.id is None  # not saved yet


def test_rejection_without_confirmation_starts_a_row_with_no_applied_date():
    app = merge(None, email("rejection"), dec(3))
    assert (app.status, app.applied_on) == (Status.REJECTED, None)


@pytest.mark.parametrize("email_type", ["other", "not_job"])
def test_emails_without_news_never_start_an_application(email_type):
    assert merge(None, email(email_type), dec(3)) is None


def test_no_company_never_starts_an_application():
    no_company = email("confirmation").model_copy(update={"company": None})
    assert merge(None, no_company, dec(3)) is None


# --- Updating an application ---------------------------------------------------------


def test_later_email_updates_status_and_last_update():
    app = merge(existing(), email("interview"), dec(5))
    assert (app.status, app.last_update, app.applied_on) == (Status.INTERVIEW, dec(5), dec(1))


def test_merge_returns_a_copy_and_leaves_the_input_alone():
    before = existing()
    merge(before, email("interview"), dec(5))
    assert before.status is Status.APPLIED


def test_missing_role_and_ref_are_filled_in_but_never_overwritten():
    app = merge(existing(role=None), email("rejection", role="Junior PM", job_ref="R9"), dec(5))
    assert (app.role, app.job_ref) == ("Junior PM", "R9")

    again = merge(app, email("other", role="Something Else", job_ref="R0"), dec(6))
    assert (again.role, again.job_ref) == ("Junior PM", "R9")


def test_applied_on_is_the_earliest_confirmation():
    app = merge(existing(applied_on=dec(5)), email("confirmation"), dec(2))
    assert app.applied_on == dec(2)


def test_older_email_does_not_move_last_update_back():
    app = merge(existing(last_update=dec(9)), email("other"), dec(4))
    assert app.last_update == dec(9)


def test_other_email_counts_as_contact():
    app = merge(existing(), email("other"), dec(4))
    assert (app.status, app.last_update) == (Status.APPLIED, dec(4))


# --- Next step and deadline ----------------------------------------------------------


def test_next_step_comes_from_the_newest_email():
    test = email("assessment", next_step="Do the online test", deadline=dec(10))
    app = merge(existing(), test, dec(5))
    assert (app.next_step, app.deadline) == ("Do the online test", dec(10))

    older = email("other", next_step="Fill in your profile")
    assert merge(app, older, dec(3)).next_step == "Do the online test"


def test_news_without_a_next_step_clears_the_old_one():
    app = existing(status=Status.ASSESSMENT, next_step="Do the online test", deadline=dec(10))
    assert merge(app, email("interview"), dec(12)).next_step is None


def test_rejection_clears_next_step():
    app = existing(status=Status.INTERVIEW, next_step="Prepare", deadline=dec(20))
    rejected = merge(app, email("rejection", next_step="Apply again next year"), dec(15))
    assert (rejected.next_step, rejected.deadline) == (None, None)
