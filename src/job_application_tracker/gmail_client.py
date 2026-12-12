"""Everything that talks to the Gmail API lives here.

Keeping it in one module means the rest of the code never needs to know
about Google's libraries, which also makes the rest easy to test.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from job_application_tracker.parsing import extract_body, internal_date_to_iso

# Read-only: the tool can look at emails but can never send, delete or change them.
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]

# Gmail allows each user a limited "quota cost" per minute. When we go too fast it answers
# 403 rateLimitExceeded (or 429). Google's client can retry those for us, waiting longer
# each time (exponential backoff: roughly 1s, 2s, 4s, ... up to ~2 minutes in total).
RETRIES = 7


@dataclass
class EmailSummary:
    id: str
    thread_id: str
    sender: str
    subject: str
    date: str


def get_service(credentials_path: Path, token_path: Path):
    """Log in to Gmail and return an API client.

    First run: opens your browser so you can approve access, then saves a
    token file. Later runs reuse (and refresh) that token silently.
    """
    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not credentials_path.exists():
                raise FileNotFoundError(
                    f"Could not find {credentials_path}. Download your OAuth client "
                    "file from Google Cloud and save it there (see README)."
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(credentials_path), SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.write_text(creds.to_json())

    return build("gmail", "v1", credentials=creds)


def list_recent(service, limit: int = 20, query: str = "") -> list[EmailSummary]:
    """Return the newest `limit` emails matching a Gmail search `query`."""
    response = service.users().messages().list(userId="me", maxResults=limit, q=query).execute()

    summaries = []
    for ref in response.get("messages", []):
        msg = (
            service.users()
            .messages()
            .get(
                userId="me",
                id=ref["id"],
                format="metadata",  # headers only, no body: fast and light
                metadataHeaders=["From", "Subject", "Date"],
            )
            .execute()
        )
        headers = {h["name"]: h["value"] for h in msg["payload"]["headers"]}
        summaries.append(
            EmailSummary(
                id=msg["id"],
                thread_id=msg["threadId"],
                sender=headers.get("From", ""),
                subject=headers.get("Subject", "(no subject)"),
                date=headers.get("Date", ""),
            )
        )
    return summaries


@dataclass
class Email:
    """One email with everything the later steps need."""

    id: str
    thread_id: str  # Gmail groups replies into threads; useful for matching later
    sender: str
    subject: str
    date: str  # ISO 8601, UTC, from Gmail's internalDate (more reliable than the Date header)
    body: str


def build_query(since: str, extra: str = "") -> str:
    """Turn a YYYY-MM-DD date plus an optional Gmail search into one Gmail query string."""
    return f"after:{since.replace('-', '/')} {extra}".strip()


def list_message_ids(service, query: str, max_emails: int | None = None) -> list[str]:
    """Return the IDs of every message matching `query`, following Gmail's pages.

    Gmail returns at most 500 IDs per request plus a `nextPageToken` when there are more.
    """
    ids: list[str] = []
    page_token = None
    while True:
        response = (
            service.users()
            .messages()
            .list(userId="me", q=query, maxResults=500, pageToken=page_token)
            .execute(num_retries=RETRIES)
        )
        ids.extend(ref["id"] for ref in response.get("messages", []))
        page_token = response.get("nextPageToken")
        if not page_token or (max_emails is not None and len(ids) >= max_emails):
            break
    return ids[:max_emails] if max_emails is not None else ids


def get_email(service, message_id: str) -> Email:
    """Download one full message and convert it into an `Email`."""
    msg = (
        service.users()
        .messages()
        .get(userId="me", id=message_id, format="full")
        .execute(num_retries=RETRIES)
    )
    payload = msg["payload"]
    headers = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
    return Email(
        id=msg["id"],
        thread_id=msg["threadId"],
        sender=headers.get("from", ""),
        subject=headers.get("subject", "(no subject)"),
        date=internal_date_to_iso(msg["internalDate"]),
        body=extract_body(payload),
    )


def iter_emails(
    service,
    since: str,
    query: str = "",
    max_emails: int | None = None,
    skip_ids: Iterable[str] = (),
) -> Iterator[Email]:
    """Yield emails received after `since` (YYYY-MM-DD), one at a time.

    A generator (`yield`) instead of a list means the caller can save each email the
    moment it arrives, so a crash halfway through doesn't lose what we already have.
    Messages whose ID is in `skip_ids` (already downloaded) are not fetched again.
    """
    skip = set(skip_ids)
    for message_id in list_message_ids(service, build_query(since, query), max_emails):
        if message_id not in skip:
            yield get_email(service, message_id)
