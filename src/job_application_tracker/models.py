"""The project's data model.

Two different things, on purpose:

* `EmailExtraction` - what the LLM reads out of ONE email. Many per application.
* `Application`     - one row of the tracker, built by merging extractions (Sunday).

Facts Gmail already gives us (date, sender, thread ID) live on `gmail_client.Email`
and are never asked of the LLM: every extra field it fills is another chance to be wrong.

The `Field(description=...)` texts double as instructions for the LLM, because the
JSON schema we send it (`EmailExtraction.model_json_schema()`) includes them.
"""

from datetime import date
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class EmailType(str, Enum):
    """What kind of email this is. Each type maps to a status (or to none)."""

    CONFIRMATION = "confirmation"  # "we received your application"
    ASSESSMENT = "assessment"  # online test, case study, recorded video interview (HireVue)
    INTERVIEW = "interview"  # invitation to talk to a real person
    OFFER = "offer"  # job offer
    REJECTION = "rejection"  # "we will not move forward"
    OTHER = "other"  # job-related but no news: account created, GDPR, reminders, my replies
    NOT_JOB = "not_job"  # the filter let through something that isn't about a job application


class Status(str, Enum):
    """Where an application stands. Declared in the order it moves through."""

    APPLIED = "applied"
    ASSESSMENT = "assessment"
    INTERVIEW = "interview"
    OFFER = "offer"
    REJECTED = "rejected"  # final: nothing comes after it

    @property
    def rank(self) -> int:
        """Position in the pipeline. A status may only change to one with a higher rank."""
        return list(Status).index(self)


# Which status each email type implies. None = this email doesn't change the status.
EMAIL_TYPE_TO_STATUS: dict[EmailType, Status | None] = {
    EmailType.CONFIRMATION: Status.APPLIED,
    EmailType.ASSESSMENT: Status.ASSESSMENT,
    EmailType.INTERVIEW: Status.INTERVIEW,
    EmailType.OFFER: Status.OFFER,
    EmailType.REJECTION: Status.REJECTED,
    EmailType.OTHER: None,
    EmailType.NOT_JOB: None,
}


class EmailExtraction(BaseModel):
    """What the LLM must return for one email. Anything else is rejected."""

    model_config = ConfigDict(extra="forbid")  # unknown keys = invalid answer

    email_type: EmailType = Field(
        description="The kind of email. Use 'not_job' if it is not about one of the "
        "recipient's job applications (newsletters, job alerts, university admissions)."
    )
    company: str | None = Field(
        description="The hiring company, e.g. 'Amadeus'. Never the recruiting platform "
        "(Workday, Greenhouse, Ashby, LinkedIn...). Null if not_job or truly unknown."
    )
    role: str | None = Field(
        description="Job title exactly as written, e.g. 'Product Manager Intern'. "
        "Null if the email does not name it. Do not guess."
    )
    job_ref: str | None = Field(
        description="Job requisition or posting ID if present, e.g. 'R2873992'. Otherwise null."
    )
    next_step: str | None = Field(
        description="Short action the candidate must take, e.g. 'Complete HireVue video "
        "interview'. Null if nothing is required."
    )
    deadline: date | None = Field(
        description="Date by which next_step must be done (YYYY-MM-DD), only if stated."
    )

    @property
    def implied_status(self) -> Status | None:
        return EMAIL_TYPE_TO_STATUS[self.email_type]


class Application(BaseModel):
    """One row of the tracker spreadsheet: everything known about one application."""

    id: int | None = None  # set by the database; None until the row is saved
    company: str
    role: str | None = None
    job_ref: str | None = None
    status: Status = Status.APPLIED
    applied_on: date | None = None  # date of the confirmation email, if we have one
    last_update: date  # date of the most recent email about it
    first_contact: date | None = None  # date of the first email about it (set by the database)
    next_step: str | None = None
    deadline: date | None = None
    thread_ids: list[str] = Field(default_factory=list)  # Gmail threads, for matching
    email_ids: list[str] = Field(default_factory=list)  # every email merged into this row
