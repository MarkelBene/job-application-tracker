"""Everything that talks to the Gmail API lives here.

Keeping it in one module means the rest of the code never needs to know
about Google's libraries, which also makes the rest easy to test.
"""

from dataclasses import dataclass
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

# Read-only: the tool can look at emails but can never send, delete or change them.
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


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
