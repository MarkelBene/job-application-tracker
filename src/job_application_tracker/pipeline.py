"""The pipeline: put new emails into the tracker database.

For each email, oldest first:   already processed? -> skip
                                match  (matching.py)  -> which application?
                                merge  (merging.py)   -> what does it change?
                                save   (storage.py)   -> email + application, one transaction

Running it twice is safe: the second run finds every email already processed and
changes nothing. A later run with new emails only processes the new ones.
"""

from dataclasses import dataclass, field
from datetime import date

from job_application_tracker.matching import find_match
from job_application_tracker.merging import merge
from job_application_tracker.models import EmailExtraction, EmailType
from job_application_tracker.storage import ProcessedEmail, Store


@dataclass
class BuildReport:
    already_done: int = 0  # processed in an earlier run
    not_extracted: int = 0  # no LLM extraction yet (run `extract` again); retried next time
    created: int = 0  # new application rows
    updated: int = 0  # emails merged into an existing row
    unlinked: int = 0  # recorded, but belong to no application (not_job, 'other' alone)
    reasons: dict[str, int] = field(default_factory=dict)  # how matches were decided

    @property
    def processed(self) -> int:
        return self.created + self.updated + self.unlinked


def build(
    store: Store,
    emails: list[dict],
    extractions: dict[str, EmailExtraction],
    my_email: str = "",
) -> BuildReport:
    """Process every email not yet in `store`.

    `emails` are rows of data/job_emails.jsonl (Gmail facts: id, thread_id, date...).
    `extractions` maps email ID -> what the LLM read from it.
    `my_email` is the user's address, to recognise their own replies ("" = unknown).
    """
    report = BuildReport()
    for email in sorted(emails, key=lambda e: e["date"]):  # oldest first, like real life
        if store.is_processed(email["id"]):
            report.already_done += 1
            continue
        extraction = extractions.get(email["id"])
        if extraction is None:
            report.not_extracted += 1
            continue

        record = ProcessedEmail(
            id=email["id"],
            thread_id=email["thread_id"],
            received_on=date.fromisoformat(email["date"][:10]),
            email_type=extraction.email_type,
        )
        if extraction.email_type is EmailType.NOT_JOB:  # the filter let it through; ignore it
            store.save(record, None)
            report.unlinked += 1
            continue

        thread_app_id = store.application_for_thread(record.thread_id)
        thread_app = store.get_application(thread_app_id) if thread_app_id else None
        # Loads every application each time: fine for hundreds, not for millions.
        match = find_match(extraction, thread_app, store.applications())
        from_me = bool(my_email) and my_email in email["sender"].lower()
        application = merge(match.application, extraction, record.received_on, from_me)
        store.save(record, application)

        if application is None:
            report.unlinked += 1
        elif match.application is None:
            report.created += 1
        else:
            report.updated += 1
            report.reasons[match.reason] = report.reasons.get(match.reason, 0) + 1
    return report
