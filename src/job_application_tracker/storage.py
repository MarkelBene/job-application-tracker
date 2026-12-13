"""SQLite storage: the tracker's memory between runs.

Two tables:

* `applications` - one row per job application (one row of the final spreadsheet).
* `emails`       - one row per email we have already processed, pointing at the
                   application it belongs to (or NULL if it belongs to none, e.g. not_job).

The `emails` table is what makes re-runs cheap: an email whose ID is already there
is skipped, so the LLM is never asked about the same email twice.

An application's Gmail threads and email IDs are not stored on the application row:
they are looked up from `emails`. Storing them twice could let the two copies disagree.

Why SQLite? It is a real SQL database in a single file, built into Python
(`import sqlite3`), with no server to install. Plenty for a few hundred emails.
"""

import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from job_application_tracker.models import Application, EmailType, Status

SCHEMA = """
CREATE TABLE IF NOT EXISTS applications (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    company     TEXT NOT NULL,
    role        TEXT,
    job_ref     TEXT,
    status      TEXT NOT NULL,
    applied_on  TEXT,            -- dates are stored as 'YYYY-MM-DD' text
    last_update TEXT NOT NULL,
    next_step   TEXT,
    deadline    TEXT
);

CREATE TABLE IF NOT EXISTS emails (
    id             TEXT PRIMARY KEY,   -- Gmail message ID: the same email can't be saved twice
    thread_id      TEXT NOT NULL,
    received_on    TEXT NOT NULL,
    email_type     TEXT NOT NULL,
    application_id INTEGER REFERENCES applications(id)  -- NULL = not linked to any application
);

-- Matching looks emails up by thread, so make that lookup fast.
CREATE INDEX IF NOT EXISTS idx_emails_thread ON emails(thread_id);
"""


@dataclass(frozen=True)
class ProcessedEmail:
    """The facts about one email that we keep after processing it (Gmail's, not the LLM's)."""

    id: str
    thread_id: str
    received_on: date
    email_type: EmailType


def _to_text(value: date | None) -> str | None:
    return value.isoformat() if value else None


def _to_date(text: str | None) -> date | None:
    return date.fromisoformat(text) if text else None


class Store:
    """All database access goes through this class; no SQL anywhere else in the project.

    Use it as a context manager so the file is always closed:

        with Store("data/tracker.db") as store:
            ...

    Pass ":memory:" instead of a path for a throwaway database (handy in tests).
    """

    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path)
        self._conn.row_factory = sqlite3.Row  # rows behave like dicts: row["company"]
        self._conn.execute("PRAGMA foreign_keys = ON")  # SQLite leaves this off by default
        self._conn.executescript(SCHEMA)  # creates the tables the first time only

    def close(self) -> None:
        self._conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # --- Writing ------------------------------------------------------------------

    def save(self, email: ProcessedEmail, application: Application | None) -> int | None:
        """Record that `email` has been processed, together with its application.

        * `application` with no id -> inserted as a new row.
        * `application` with an id -> that row is updated.
        * `application` is None    -> the email is linked to nothing (e.g. not_job).

        Both writes happen in ONE transaction: if anything fails (a crash, or the email
        was already saved), neither is kept. Otherwise a crash between the two could
        update an application but forget the email was processed, and the next run
        would apply the same email twice. Returns the application's id.
        """
        with self._conn:  # commits at the end of the block, rolls back on any error
            app_id = None
            if application is not None:
                app_id = self._write_application(application)
            self._conn.execute(
                "INSERT INTO emails (id, thread_id, received_on, email_type, application_id) "
                "VALUES (?, ?, ?, ?, ?)",
                (email.id, email.thread_id, _to_text(email.received_on),
                 email.email_type.value, app_id),
            )  # fmt: skip
        return app_id

    def _write_application(self, app: Application) -> int:
        values = (
            app.company, app.role, app.job_ref, app.status.value, _to_text(app.applied_on),
            _to_text(app.last_update), app.next_step, _to_text(app.deadline),
        )  # fmt: skip
        if app.id is None:
            cursor = self._conn.execute(
                "INSERT INTO applications (company, role, job_ref, status, applied_on, "
                "last_update, next_step, deadline) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                values,
            )
            return cursor.lastrowid
        cursor = self._conn.execute(
            "UPDATE applications SET company = ?, role = ?, job_ref = ?, status = ?, "
            "applied_on = ?, last_update = ?, next_step = ?, deadline = ? WHERE id = ?",
            (*values, app.id),
        )
        if cursor.rowcount == 0:
            raise KeyError(f"No application with id {app.id}")
        return app.id

    # --- Reading ------------------------------------------------------------------

    def is_processed(self, email_id: str) -> bool:
        row = self._conn.execute("SELECT 1 FROM emails WHERE id = ?", (email_id,)).fetchone()
        return row is not None

    def processed_ids(self) -> set[str]:
        return {row["id"] for row in self._conn.execute("SELECT id FROM emails")}

    def application_for_thread(self, thread_id: str) -> int | None:
        """The application an earlier email in this Gmail thread belongs to, if any."""
        row = self._conn.execute(
            "SELECT application_id FROM emails "
            "WHERE thread_id = ? AND application_id IS NOT NULL LIMIT 1",
            (thread_id,),
        ).fetchone()
        return row["application_id"] if row else None

    def get_application(self, app_id: int) -> Application:
        row = self._conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
        if row is None:
            raise KeyError(f"No application with id {app_id}")
        return self._row_to_application(row)

    def applications(self) -> list[Application]:
        """Every application, most recently updated first (the spreadsheet's order)."""
        rows = self._conn.execute("SELECT * FROM applications ORDER BY last_update DESC, id")
        return [self._row_to_application(row) for row in rows]

    def _row_to_application(self, row: sqlite3.Row) -> Application:
        emails = self._conn.execute(
            "SELECT id, thread_id, received_on FROM emails "
            "WHERE application_id = ? ORDER BY received_on",
            (row["id"],),
        ).fetchall()
        return Application(
            id=row["id"],
            company=row["company"],
            role=row["role"],
            job_ref=row["job_ref"],
            status=Status(row["status"]),
            applied_on=_to_date(row["applied_on"]),
            last_update=_to_date(row["last_update"]),
            first_contact=_to_date(emails[0]["received_on"]) if emails else None,
            next_step=row["next_step"],
            deadline=_to_date(row["deadline"]),
            thread_ids=list(dict.fromkeys(e["thread_id"] for e in emails)),  # unique, in order
            email_ids=[e["id"] for e in emails],
        )
