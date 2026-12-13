"""Merging: how one email changes an application. Pure functions, no database.

The rules:

* Status only moves forward (applied < assessment < interview < offer < rejected).
  A late "thanks for applying" never undoes an interview; nothing comes after rejected.
* Role and job ref are filled in when missing, never overwritten: the first email
  that names them is usually the most formal one.
* `applied_on` is the date of the earliest confirmation; `last_update` the newest email.
* `next_step` and `deadline` come from the newest email that says something
  (news or a requested action). A rejection clears them: nothing is left to do.
* A reminder that doesn't repeat the deadline keeps the old one. A reminder is an email
  at the same stage, with a task, arriving BEFORE the known deadline. Arriving on or
  after it, it's more likely a new task (an online test, then a video interview), and
  an old date attached to a new task could hide it, so the date is not carried over.
* Your own reply in an application's thread clears the next step: replying usually
  means you did what was asked ("I have submitted the form"). Your emails never change
  the status or start an application, even if they quote the company's text.
* Only emails that imply a status may START an application. An 'other' email (account
  created, GDPR notice, reminder) can update a row but never creates one, so it can't
  invent applications.

Because the rules only take maximums, minimums and "fill if empty", the result is the
same whatever order the emails arrive in (except next_step, which follows the newest).
"""

from datetime import date

from job_application_tracker.models import Application, EmailExtraction, EmailType, Status


def advance(current: Status, new: Status | None) -> Status:
    """The status after an email implying `new`. Never moves backwards."""
    if new is not None and new.rank > current.rank:
        return new
    return current


def merge(
    application: Application | None,
    extraction: EmailExtraction,
    received_on: date,
    from_me: bool = False,
) -> Application | None:
    """Apply one email to an application (None = there is no application yet).

    `from_me` = the user sent this email (a reply), so it's not news from the company.
    Returns the updated application, a new one, or None when the email doesn't
    start an application. The input is never modified: a changed copy is returned.
    """
    if from_me:
        if application is None:
            return None
        return application.model_copy(
            update={
                "last_update": max(application.last_update, received_on),
                "next_step": None,  # you replied: assume you acted on it
                "deadline": None,
            }
        )

    implied = extraction.implied_status
    confirmed_on = received_on if extraction.email_type is EmailType.CONFIRMATION else None

    if application is None:
        if implied is None or not extraction.company:
            return None  # 'other' / 'not_job', or we don't know whose job it is
        new = Application(
            company=extraction.company,
            role=extraction.role,
            job_ref=extraction.job_ref,
            status=implied,
            applied_on=confirmed_on,
            last_update=received_on,
        )
        return _set_next_step(new, extraction)

    updated = application.model_copy(
        update={
            "status": advance(application.status, implied),
            "role": application.role or extraction.role,
            "job_ref": application.job_ref or extraction.job_ref,
            "applied_on": _earliest(application.applied_on, confirmed_on),
            "last_update": max(application.last_update, received_on),
        }
    )
    says_something = implied is not None or extraction.next_step is not None
    if received_on >= application.last_update and says_something:
        reminder = (
            implied is application.status
            and extraction.next_step is not None
            and extraction.deadline is None
            and application.deadline is not None
            and received_on < application.deadline
        )
        deadline = application.deadline if reminder else extraction.deadline
        updated = _set_next_step(updated, extraction).model_copy(update={"deadline": deadline})
    if updated.status is Status.REJECTED:
        updated = updated.model_copy(update={"next_step": None, "deadline": None})
    return updated


def _set_next_step(application: Application, extraction: EmailExtraction) -> Application:
    return application.model_copy(
        update={"next_step": extraction.next_step, "deadline": extraction.deadline}
    )


def _earliest(a: date | None, b: date | None) -> date | None:
    dates = [d for d in (a, b) if d is not None]
    return min(dates) if dates else None
