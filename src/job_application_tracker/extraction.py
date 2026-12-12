"""Step 8: ask an LLM to turn one job email into a validated `EmailExtraction`.

Three layers keep the output trustworthy:
    1. The prompt   - explains each email type, with the tricky cases we saw in real data.
    2. The schema   - the backend (see llm.py) forces the model to answer with JSON matching
                      our Pydantic model, and parses it for us.
    3. Code checks  - `clean()` fixes things a schema can't express (e.g. "company must
                      not be Workday").
"""

from job_application_tracker.llm import LLMBackend, LLMError
from job_application_tracker.models import EmailExtraction, EmailType

MAX_BODY_CHARS = 6000  # long newsletters add cost, not information; the point is near the top

SYSTEM_PROMPT = """\
You read emails from a candidate's inbox and extract facts about their job applications.
Answer only with the requested JSON. Copy facts from the email; never guess.

Choose email_type:
- confirmation: the company received the application ("thank you for applying").
- assessment: an online test, case study, game, or RECORDED video interview (e.g. HireVue),
  either an invitation or a "thanks for completing it".
- interview: an invitation to talk live with a person (call, video call, on-site).
- offer: a job offer.
- rejection: the company will not continue. Often polite and vague: "we have decided to move
  forward with other candidates", "not moving forward", "hemos decidido no continuar".
  A rejection can arrive with a neutral subject like "An update on your application".
- other: about an application but with no news: candidate account created, password or
  login codes, GDPR/data deletion notices, reminders, auto-replies, the candidate's own reply.
- not_job: not about one of the candidate's job applications: job alerts and
  recommendations, newsletters, university or master's admissions, shopping, travel.

company: the employer, never the recruiting platform. Emails are often sent through
Workday, Greenhouse, Ashby, Lever, Workable, HireVue or LinkedIn; the employer then appears
in the sender name ("Acme Hiring Team"), the address (acme@myworkday.com), the subject or the
signature. Use the company's usual short name ("Revolut", not "Revolut Ltd").

Emails can be in any language; always write next_step in English.\
"""

# Recruiting platforms that must never be reported as the hiring company.
PLATFORM_NAMES = {
    "workday", "greenhouse", "ashby", "lever", "workable", "hirevue", "linkedin",
    "personio", "teamtailor", "recruitee", "softgarden", "smartrecruiters", "icims", "jobvite",
}  # fmt: skip


ExtractionError = LLMError  # one error type for "this email could not be extracted"


def build_user_message(sender: str, subject: str, date: str, body: str) -> str:
    return f"From: {sender}\nSubject: {subject}\nDate: {date}\n\n{body[:MAX_BODY_CHARS]}"


def clean(extraction: EmailExtraction) -> EmailExtraction:
    """Rules the JSON schema cannot enforce. Returns a corrected copy."""
    data = extraction.model_dump()

    # Strip stray whitespace; turn empty strings into null.
    for key in ("company", "role", "job_ref", "next_step"):
        if isinstance(data[key], str):
            data[key] = data[key].strip() or None

    # A recruiting platform is never the employer.
    if data["company"] and data["company"].lower() in PLATFORM_NAMES:
        data["company"] = None

    # Non-job emails carry no application facts.
    if extraction.email_type is EmailType.NOT_JOB:
        data.update(company=None, role=None, job_ref=None, next_step=None, deadline=None)

    return EmailExtraction.model_validate(data)


def extract(
    backend: LLMBackend, sender: str, subject: str, date: str, body: str
) -> EmailExtraction:
    """Send one email to the chosen LLM and return the cleaned, validated extraction."""
    user = build_user_message(sender, subject, date, body)
    return clean(backend.parse(SYSTEM_PROMPT, user, EmailExtraction))
