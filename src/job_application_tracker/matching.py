"""Matching: which existing application does a new email belong to?

Rules, strongest first:

1. Same Gmail thread as an earlier email -> same application.
   (Unless the email clearly names a different job: some companies reuse one thread.)
2. Same company and same job reference (e.g. 'R2873992').
3. Same company and same role, compared loosely.
4. Same company, and the email doesn't name a role -> the most likely open application there.

Two things are never the same application:
* the job refs or the roles are both known and different ("Product Manager Intern"
  vs "Product Management Intern" with different refs);
* a new confirmation and an application that was already rejected: that is you
  applying again, so it starts a new row.

Rule 4 is only for news (assessment, interview, offer, rejection): those emails often
leave out the role. A confirmation is how a NEW application starts, and an 'other' email
carries no news, so both need the thread, the job ref or the role to agree.

Everything here is a pure function (no database, no LLM), so it's easy to test.
"""

import re
import unicodedata
from dataclasses import dataclass

from job_application_tracker.models import Application, EmailExtraction, EmailType, Status

# Emails that move an application forward. Only these may match on company alone (rule 4).
NEWS = {EmailType.ASSESSMENT, EmailType.INTERVIEW, EmailType.OFFER, EmailType.REJECTION}

# "(m/f/d)", "(m/w/d)", "f/m/x"... gender tags that German/Austrian job titles add.
GENDER_TAG = re.compile(r"\(?\b[mfwdx](?:\s*/\s*[mfwdx]){1,3}\b\)?")

# Legal-form words that say nothing about which company it is.
LEGAL_SUFFIXES = {
    "ab", "ag", "as", "bv", "co", "corp", "corporation", "gmbh", "inc", "kg", "limited",
    "llc", "ltd", "nv", "oy", "plc", "sa", "se", "sl", "slu", "spa", "srl",
}  # fmt: skip


def _plain(text: str) -> str:
    """Lowercase, without accents: 'Société' -> 'societe'."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text)


def _singular(word: str) -> str:
    """'interns' -> 'intern'. Crude, but applied to both sides, so it only has to be consistent."""
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def role_key(role: str) -> frozenset[str]:
    """What's left of a job title after ignoring case, punctuation, word order,
    plurals and gender tags. Two roles with the same key are the same role."""
    text = GENDER_TAG.sub(" ", _plain(role))
    return frozenset(_singular(w) for w in _words(text))


def company_names(company: str) -> list[tuple[str, ...]]:
    """The names a company goes by, as word tuples, without legal suffixes.

    'Auction Group A/S (Autoproff)' -> [('auction', 'group'), ('autoproff',)]
    """
    text = _plain(company)
    text = re.sub(r"(?<=\w)[./](?=\w)", "", text)  # 'a/s' -> 'as', 's.l.' -> 'sl'
    parts = [re.sub(r"\(.*?\)", " ", text), *re.findall(r"\((.*?)\)", text)]
    names = []
    for part in parts:
        words = _words(part)
        while words and words[-1] in LEGAL_SUFFIXES:
            words.pop()
        if words:
            names.append(tuple(words))
    return names


def same_company(a: str, b: str) -> bool:
    """True if one name starts with the other, word by word:
    'Red Bull' = 'Red Bull Media House', 'Mercadona' = 'Mercadona Tech'."""
    for x in company_names(a):
        for y in company_names(b):
            shorter, longer = sorted((x, y), key=len)
            if longer[: len(shorter)] == shorter:
                return True
    return False


def _contradicts(extraction: EmailExtraction, app: Application) -> bool:
    """Both sides name the job, and the names disagree."""
    if extraction.job_ref and app.job_ref and extraction.job_ref != app.job_ref:
        return True
    roles_known = bool(extraction.role and app.role)
    return roles_known and role_key(extraction.role) != role_key(app.role)


def _strength(extraction: EmailExtraction, app: Application) -> tuple[int, str]:
    """How strong the evidence is that `app` is the job this email talks about.
    Only called for applications at the same company that don't contradict the email."""
    if extraction.job_ref and app.job_ref == extraction.job_ref:
        return 3, "job_ref"  # rule 2
    if extraction.role and app.role:
        return 2, "company+role"  # rule 3 (the roles agree, or _contradicts would have said so)
    return 1, "company"  # rule 4: one side doesn't name the role


@dataclass(frozen=True)
class Match:
    application: Application | None  # None = no existing application fits
    reason: str  # which rule decided, for debugging and the CLI output


def find_match(
    extraction: EmailExtraction,
    thread_application: Application | None,
    applications: list[Application],
) -> Match:
    """Pick the existing application this email belongs to.

    `thread_application` is the application an earlier email in the same Gmail
    thread belongs to (from `Store.application_for_thread`), or None.
    """
    # Rule 1: the thread.
    if thread_application and not _contradicts(extraction, thread_application):
        return Match(thread_application, "thread")

    if not extraction.company:
        return Match(None, "no company")

    candidates = [
        app
        for app in applications
        if same_company(extraction.company, app.company) and not _contradicts(extraction, app)
    ]
    if extraction.email_type is EmailType.CONFIRMATION:  # applying again after a rejection
        candidates = [app for app in candidates if app.status is not Status.REJECTED]
    if extraction.email_type not in NEWS:  # company alone isn't enough to join a row
        candidates = [app for app in candidates if _strength(extraction, app)[0] >= 2]
    if not candidates:
        return Match(None, "new")

    def preference(app: Application):
        # Strongest rule first; then still-open applications; then the most recently active.
        return _strength(extraction, app)[0], app.status is not Status.REJECTED, app.last_update

    best = max(candidates, key=preference)
    return Match(best, _strength(extraction, best)[1])
