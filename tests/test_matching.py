"""Tests for matching. Each case mirrors a pattern seen in real application emails,
with made-up company names."""

from datetime import date

import pytest

from job_application_tracker.matching import company_names, find_match, role_key, same_company
from job_application_tracker.models import Application, EmailExtraction, Status


def app(id, company="Acme", role="Product Intern", job_ref=None, status=Status.APPLIED, day=1):
    return Application(
        id=id, company=company, role=role, job_ref=job_ref, status=status,
        last_update=date(2026, 12, day),
    )  # fmt: skip


def email(company="Acme", role="Product Intern", job_ref=None, email_type="rejection"):
    return EmailExtraction(
        email_type=email_type, company=company, role=role, job_ref=job_ref,
        next_step=None, deadline=None,
    )  # fmt: skip


# --- Comparing names ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("AI Product Manager Intern (m/f/d)", "AI Product Manager Intern"),
        ("Junior Product Manager (m/w/d)", "junior product manager"),
        ("Junior Product Analyst Interns", "Junior Product Analyst Intern"),
        ("Internship 6 months digital product management", "internship 6 months Digital Product Management"),
        ("Graduate Programme 2027: Product Owner (UX)", "Graduate Programme 2027 - Product Owner (UX)"),
        ("UX/UI Designer", "UX UI designer"),
    ],
)  # fmt: skip
def test_same_role_written_differently(a, b):
    assert role_key(a) == role_key(b)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Product Manager Intern", "Product Management Intern"),
        ("Product Manager", "Senior Product Manager"),
    ],
)
def test_different_roles_stay_different(a, b):
    assert role_key(a) != role_key(b)


def test_company_names_drop_legal_form_and_keep_the_alias_in_brackets():
    assert company_names("Holmgard Group A/S (Brightcar)") == [
        ("holmgard", "group"),
        ("brightcar",),
    ]
    assert company_names("Zorro Software S.L.") == [("zorro", "software")]


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Blue Fox", "Blue Fox Media House"),  # a division of the company
        ("Brightcar", "Holmgard Group A/S (Brightcar)"),  # brand name vs legal name
        ("Société Générale", "societe generale"),  # accents and case
        ("Acme GmbH", "Acme"),
    ],
)
def test_same_company_written_differently(a, b):
    assert same_company(a, b)


@pytest.mark.parametrize(("a", "b"), [("Blue Fox", "Blue Falcon"), ("Acme", "Acmetech")])
def test_different_companies(a, b):
    assert not same_company(a, b)


# --- Rule 1: the thread ------------------------------------------------------------


def test_thread_wins_even_without_company():
    thread_app = app(1)
    match = find_match(email(company=None, role=None), thread_app, [thread_app])
    assert (match.application, match.reason) == (thread_app, "thread")


def test_thread_is_ignored_when_the_email_names_another_role():
    """Some companies send rejections for two different roles in the same thread."""
    designer = app(1, role="Interaction Designer")
    match = find_match(email(role="Data Graduate Programme"), designer, [designer])
    assert match.application is None


# --- Rules 2-4 -------------------------------------------------------------------


def test_job_ref_beats_role():
    a = app(1, role="Product Intern", job_ref="R1")
    b = app(2, role=None, job_ref="R2", day=5)
    match = find_match(email(role=None, job_ref="R2"), None, [a, b])
    assert (match.application, match.reason) == (b, "job_ref")


def test_different_job_refs_never_match_even_with_similar_roles():
    existing = app(1, role="Product Manager Intern 2027", job_ref="132510")
    match = find_match(
        email(role="Product Manager Intern 2027", job_ref="134996"), None, [existing]
    )
    assert match.application is None


def test_same_company_and_role():
    a = app(1, role="UX Researcher")
    b = app(2, role="Product Intern")
    match = find_match(email(role="Product Intern (m/f/d)"), None, [a, b])
    assert (match.application, match.reason) == (b, "company+role")


def test_email_without_role_goes_to_the_most_recent_open_application():
    """Two open applications at one company, two rejections that don't say which role."""
    older = app(1, role="Graduate PM", day=3)
    newer = app(2, role="Summer Intern", day=4)
    closed = app(3, role="UX Designer", status=Status.REJECTED, day=9)

    match = find_match(email(role=None), None, [older, newer, closed])
    assert (match.application, match.reason) == (newer, "company")


def test_application_without_role_accepts_an_email_with_one():
    """The confirmation didn't name the role; the rejection does."""
    existing = app(1, role=None)
    match = find_match(email(role="Junior Product Manager"), None, [existing])
    assert match.application == existing


def test_exact_role_beats_unknown_role():
    unknown = app(1, role=None, day=9)
    exact = app(2, role="Product Intern", day=1)
    assert find_match(email(), None, [unknown, exact]).application == exact


def test_confirmation_after_rejection_is_a_new_application():
    """Applied, got rejected, applied again a month later: two rows."""
    rejected = app(1, status=Status.REJECTED)
    match = find_match(email(email_type="confirmation"), None, [rejected])
    assert (match.application, match.reason) == (None, "new")


def test_confirmation_does_not_join_a_row_on_company_alone():
    """Assessments without a role, then a confirmation for a named role: a different job."""
    unnamed = app(1, role=None, status=Status.ASSESSMENT)
    match = find_match(email(role="Product Designer", email_type="confirmation"), None, [unnamed])
    assert match.application is None


def test_email_without_news_does_not_join_a_row_on_company_alone():
    unnamed = app(1, role=None, status=Status.ASSESSMENT)
    match = find_match(email(role="Product Designer", email_type="other"), None, [unnamed])
    assert match.application is None


def test_confirmation_with_same_role_joins_the_open_application():
    """Some companies send a second 'we received your application' for the same job."""
    existing = app(1)
    assert find_match(email(email_type="confirmation"), None, [existing]).application == existing


def test_rejection_after_rejection_still_matches():
    rejected = app(1, status=Status.REJECTED)
    assert find_match(email(email_type="rejection"), None, [rejected]).application == rejected


def test_other_company_is_never_matched():
    assert find_match(email(company="Globex"), None, [app(1)]).application is None


def test_no_company_and_no_thread():
    assert find_match(email(company=None), None, [app(1)]).reason == "no company"
