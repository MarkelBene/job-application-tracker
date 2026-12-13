"""End-to-end tests of the pipeline (match -> merge -> save) on a tiny fake inbox.

These are the "done when" checks for Sunday morning:
running it twice gives the same result, and a later email updates the existing row.
"""

import pytest

from job_application_tracker.models import EmailExtraction, Status
from job_application_tracker.pipeline import build
from job_application_tracker.storage import Store


def gmail(id, thread, day, sender="jobs@acme.com"):
    return {
        "id": id, "thread_id": thread, "sender": sender,
        "date": f"2026-12-{day:02d}T09:00:00+00:00",
    }  # fmt: skip


def llm(email_type, company="Acme", role="Product Intern", next_step=None):
    return EmailExtraction(
        email_type=email_type, company=company, role=role, job_ref=None,
        next_step=next_step, deadline=None,
    )  # fmt: skip


INBOX = [
    gmail("a1", "ta", 1),  # Acme: confirmation
    gmail("a2", "ta2", 4),  # Acme: assessment, different thread, no role named
    gmail("g1", "tg", 2),  # Globex: confirmation
    gmail("n1", "tn", 3),  # a newsletter the filter let through
]
EXTRACTIONS = {
    "a1": llm("confirmation"),
    "a2": llm("assessment", role=None, next_step="Online test"),
    "g1": llm("confirmation", company="Globex", role="UX Intern"),
    "n1": llm("not_job", company=None, role=None),
}


@pytest.fixture
def store():
    with Store(":memory:") as s:
        yield s


def test_builds_one_row_per_application(store):
    report = build(store, INBOX, EXTRACTIONS)

    acme, globex = sorted(store.applications(), key=lambda a: a.company)
    assert (acme.status, acme.next_step, acme.email_ids) == (
        Status.ASSESSMENT, "Online test", ["a1", "a2"],
    )  # fmt: skip
    assert globex.status is Status.APPLIED
    assert (report.created, report.updated, report.unlinked) == (2, 1, 1)


def test_running_twice_gives_the_same_result(store):
    build(store, INBOX, EXTRACTIONS)
    first = store.applications()

    second_report = build(store, INBOX, EXTRACTIONS)

    assert store.applications() == first
    assert second_report.processed == 0
    assert second_report.already_done == len(INBOX)


def test_a_later_email_updates_the_existing_row(store):
    build(store, INBOX, EXTRACTIONS)
    [acme_id] = [a.id for a in store.applications() if a.company == "Acme"]

    later = gmail("a3", "ta3", 9)
    report = build(store, [*INBOX, later], {**EXTRACTIONS, "a3": llm("interview")})

    acme = store.get_application(acme_id)
    assert (acme.status, acme.last_update.day, acme.next_step) == (Status.INTERVIEW, 9, None)
    assert len(store.applications()) == 2  # updated, not duplicated
    assert (report.processed, report.updated) == (1, 1)


def test_data_survives_between_runs(tmp_path):
    path = tmp_path / "tracker.db"
    with Store(path) as store:
        build(store, INBOX, EXTRACTIONS)
    with Store(path) as store:  # next day, new process
        assert build(store, INBOX, EXTRACTIONS).processed == 0
        assert len(store.applications()) == 2


def test_email_without_extraction_is_retried_next_time(store):
    missing = {k: v for k, v in EXTRACTIONS.items() if k != "g1"}
    assert build(store, INBOX, missing).not_extracted == 1
    assert not store.is_processed("g1")

    build(store, INBOX, EXTRACTIONS)  # after `job-tracker extract` caught up
    assert store.is_processed("g1")


def test_other_email_before_any_confirmation_creates_nothing(store):
    """Decision (a): 'your candidate account was created' alone is not an application."""
    build(store, [gmail("o1", "to", 1)], {"o1": llm("other")})
    assert store.applications() == []
    assert store.is_processed("o1")


def test_not_job_email_in_an_application_thread_changes_nothing(store):
    build(store, [gmail("a1", "ta", 1)], {"a1": llm("confirmation")})
    build(store, [gmail("x1", "ta", 8)], {"x1": llm("not_job", company=None, role=None)})
    [acme] = store.applications()
    assert (acme.last_update.day, acme.email_ids) == (1, ["a1"])


def test_your_reply_in_the_thread_clears_the_next_step(store):
    request = llm("confirmation", next_step="Upload the form within 48 hours")
    my_reply = llm("other", next_step="Upload the form within 48 hours")  # quoted text
    inbox = [gmail("a1", "ta", 1), gmail("r1", "ta", 2, sender="Me <Me@Example.com>")]

    build(store, inbox, {"a1": request, "r1": my_reply}, my_email="me@example.com")

    [acme] = store.applications()
    assert (acme.next_step, acme.email_ids) == (None, ["a1", "r1"])


def test_without_my_email_a_reply_is_read_like_any_other_email(store):
    request = llm("confirmation", next_step="Upload the form")
    inbox = [gmail("a1", "ta", 1), gmail("r1", "ta", 2, sender="me@example.com")]
    build(store, inbox, {"a1": request, "r1": llm("other", next_step="Upload the form")})
    assert store.applications()[0].next_step == "Upload the form"
