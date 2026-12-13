"""Cheap rule-based filter: is this email about one of my job applications?

This runs before the (slow, paid) LLM step, so it is tuned to *catch everything*
(high recall) even if a few non-job emails slip through (lower precision):
a missed job email is lost forever, a false alarm only costs one LLM call.

Rules are checked in order, and the first one that matches decides:
    1. Exclude   - known look-alikes (job alerts, recommendations).
    2. ATS sender - email sent by an applicant-tracking system (Workday, Greenhouse...).
    3. Recruiter  - the sender's name or address says careers/recruiting/talent/hiring.
    4. Keywords   - application words in the subject or the start of the body (EN/ES/DE/IT/FR/NL/PL).
    5. Otherwise  - not a job email.
"""

import re
from dataclasses import dataclass

# 1. Subjects that look job-related but are only alerts or recommendations.
EXCLUDE_SUBJECT = re.compile(
    r"solicita ya|tu empleo caduca|job alert|new job\(s\) match|jobs? you may be interested"
    r"|recommended jobs|empleos que te pueden interesar|is hiring|refer an intern",
    re.IGNORECASE,
)

# 2. Applicant-tracking systems: companies send through these, so the domain alone is a signal.
#    Matched as a suffix, so "myworkday.com" also covers "acme@myworkday.com".
ATS_DOMAINS = (
    "workday.com", "myworkday.com", "greenhouse-mail.io", "greenhouse.io", "ashbyhq.com",
    "lever.co", "workablemail.com", "workable.com", "personio.de", "personio.com",
    "teamtailor-mail.com", "recruitee-mail.com", "recruitee-inbox.com", "recruiteemail.com",
    "softgarden.io", "pinpoint.email", "hirevue.com", "icims.com", "jobvite.com",
    "smartrecruiters.com", "successfactors.com", "successfactors.eu", "taleo.net", "join.com",
    "njoyn.com", "alvalabs.io", "factorial.app", ".jobs",
)  # fmt: skip

# 3. Recruiting words in the sender ("Acme Worldwide Recruiting", careers@..., talent@...).
RECRUITER_SENDER = re.compile(r"career|recruit|talent|hiring", re.IGNORECASE)

# 4a. Words in the subject that mean "this is about an application", in several languages.
SUBJECT_KEYWORDS = re.compile(
    r"applica|applying|applied|candida|interview|assessment|your resume|job submission"
    r"|offer status|job offer|thanks for your interest in"
    r"|solicitud|entrevista|evaluaci[oó]n"  # es
    r"|bewerbung|vorstellungsgespr"  # de
    r"|candidatura|colloquio"  # it
    r"|candidature|entretien"  # fr
    r"|sollicitatie"  # nl
    r"|aplikac",  # pl
    re.IGNORECASE,
)

# 4b. Stronger phrases for the body, where loose words like "application" would match too much.
BODY_PHRASES = re.compile(
    r"thank you for (applying|your application|your interest in)|your application (for|to)"
    r"|received your (application|resume)|we have received your|next steps? in (the|your) (process|application)"
    r"|tu solicitud|tu candidatura|gracias por (solicitar|tu inter[eé]s)"
    r"|deine bewerbung|ihre bewerbung|la tua candidatura|votre candidature",
    re.IGNORECASE,
)
BODY_CHARS = 1500  # only look at the start of the body: that's where the purpose is stated


@dataclass
class FilterResult:
    is_job: bool
    reason: str  # which rule decided, so we can debug misses and false alarms


def sender_domain(sender: str) -> str:
    """'Acme Workday <acme@myworkday.com>' -> 'myworkday.com'."""
    match = re.search(r"@([\w.-]+)", sender)
    return match.group(1).lower() if match else ""


def classify(sender: str, subject: str, body: str) -> FilterResult:
    """Decide whether one email is job-related, and say why."""
    if EXCLUDE_SUBJECT.search(subject):
        return FilterResult(False, "excluded: alert or recommendation")

    domain = sender_domain(sender)
    if domain.endswith(ATS_DOMAINS):
        return FilterResult(True, f"ATS sender: {domain}")

    if match := RECRUITER_SENDER.search(sender):
        return FilterResult(True, f"recruiter sender: {match.group(0)!r}")

    if match := SUBJECT_KEYWORDS.search(subject):
        return FilterResult(True, f"subject keyword: {match.group(0)!r}")

    if match := BODY_PHRASES.search(body[:BODY_CHARS]):
        return FilterResult(True, f"body phrase: {match.group(0)!r}")

    return FilterResult(False, "no job signal")
