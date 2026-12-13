"""Tests for the SQLite store: what is saved comes back the same, and survives a restart."""

import sqlite3
from datetime import date

import pytest

from job_application_tracker.models import Application, EmailType, Status
from job_application_tracker.storage import ProcessedEmail, Store


def make_email(email_id="m1", thread_id="t1", day=1, email_type=EmailType.CONFIRMATION):
    return ProcessedEmail(email_id, thread_id, date(2026, 12, day), email_type)


def make_app(**changes):
    fields = {
        "company": "Acme", "role": "Product Intern", "job_ref": "R123",
        "status": Status.APPLIED, "applied_on": date(2026, 12, 1),
        "last_update": date(2026, 12, 1), "next_step": None, "deadline": None,
    }  # fmt: skip
    return Application(**(fields | changes))


@pytest.fixture
def store():
    with Store(":memory:") as s:
        yield s


def test_new_store_is_empty(store):
    assert store.applications() == []
    assert store.processed_ids() == set()


def test_saved_application_comes_back_identical(store):
    app = make_app(next_step="Complete test", deadline=date(2026, 12, 20))
    app_id = store.save(make_email(), app)

    loaded = store.get_application(app_id)
    assert loaded == app.model_copy(
        update={
            "id": app_id,
            "thread_ids": ["t1"],
            "email_ids": ["m1"],
            "first_contact": date(2026, 12, 1),
        }
    )


def test_saving_marks_email_as_processed(store):
    store.save(make_email("m1"), make_app())
    assert store.is_processed("m1")
    assert not store.is_processed("m2")


def test_email_without_application_is_still_remembered(store):
    store.save(make_email("spam", email_type=EmailType.NOT_JOB), None)
    assert store.is_processed("spam")  # so the LLM is not asked about it again
    assert store.applications() == []


def test_updating_an_application_keeps_one_row_and_collects_its_emails(store):
    app_id = store.save(make_email("m1", "t1", day=1), make_app())
    app = store.get_application(app_id)

    later = app.model_copy(update={"status": Status.INTERVIEW, "last_update": date(2026, 12, 5)})
    store.save(make_email("m2", "t2", day=5, email_type=EmailType.INTERVIEW), later)

    [only] = store.applications()
    assert only.status is Status.INTERVIEW
    assert only.email_ids == ["m1", "m2"]
    assert only.thread_ids == ["t1", "t2"]
    assert only.first_contact == date(2026, 12, 1)  # the earliest email, not the latest


def test_application_for_thread(store):
    app_id = store.save(make_email("m1", "t1"), make_app())
    store.save(make_email("m2", "t9", email_type=EmailType.NOT_JOB), None)

    assert store.application_for_thread("t1") == app_id
    assert store.application_for_thread("t9") is None  # thread exists, but no application
    assert store.application_for_thread("unknown") is None


def test_applications_are_listed_most_recent_first(store):
    store.save(make_email("m1", day=1), make_app(company="Old", last_update=date(2026, 12, 1)))
    store.save(make_email("m2", day=9), make_app(company="New", last_update=date(2026, 12, 9)))
    assert [a.company for a in store.applications()] == ["New", "Old"]


def test_data_survives_closing_and_reopening(tmp_path):
    path = tmp_path / "tracker.db"
    with Store(path) as store:
        store.save(make_email("m1"), make_app())

    with Store(path) as reopened:  # a later run of the program
        assert reopened.is_processed("m1")
        assert reopened.applications()[0].company == "Acme"


def test_updating_a_missing_application_fails(store):
    with pytest.raises(KeyError):
        store.save(make_email(), make_app(id=42))


def test_a_failed_save_leaves_nothing_half_written(store):
    """Saving an email twice fails, and the application change that came with it is undone."""
    app_id = store.save(make_email("m1"), make_app())
    changed = store.get_application(app_id).model_copy(update={"status": Status.OFFER})

    with pytest.raises(sqlite3.IntegrityError):
        store.save(make_email("m1"), changed)  # same email ID again

    assert store.get_application(app_id).status is Status.APPLIED  # rolled back
