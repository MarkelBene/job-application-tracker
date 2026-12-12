"""Command-line entry point.

Examples:
    job-tracker peek
    job-tracker peek --limit 50 --query "applying"
    job-tracker fetch --since 2026-09-01 --limit 200
"""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from job_application_tracker import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="job-tracker",
        description="Build a job-application tracker from your Gmail inbox.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    peek = sub.add_parser("peek", help="Show your most recent emails (checks the Gmail login).")
    peek.add_argument("--limit", type=int, default=20, help="How many emails to show.")
    peek.add_argument("--query", default="", help='Gmail search, e.g. "thank you for applying".')

    fetch = sub.add_parser("fetch", help="Download full emails and save them to a JSONL file.")
    fetch.add_argument("--since", help="YYYY-MM-DD. Defaults to SINCE_DATE from .env.")
    fetch.add_argument("--limit", type=int, default=None, help="Stop after this many emails.")
    fetch.add_argument("--query", default="", help="Extra Gmail search to narrow results.")
    fetch.add_argument("--out", type=Path, default=Path("data/emails.jsonl"), help="Output file.")
    return parser


def cmd_peek(limit: int, query: str) -> int:
    # Imported here so `job-tracker --help` works even before Google setup.
    from job_application_tracker.config import load_settings
    from job_application_tracker.gmail_client import get_service, list_recent

    settings = load_settings()  # get settings
    service = get_service(settings.credentials_path, settings.token_path)
    for email in list_recent(service, limit=limit, query=query):
        print(f"{email.date[:16]:<16}  {email.sender[:30]:<30}  {email.subject}")
    return 0


def cmd_fetch(since: str | None, limit: int | None, query: str, out: Path) -> int:
    from job_application_tracker.config import load_settings
    from job_application_tracker.gmail_client import fetch_emails, get_service

    settings = load_settings()
    service = get_service(settings.credentials_path, settings.token_path)
    since = since or settings.since_date

    print(f"Fetching emails since {since}...")
    emails = fetch_emails(service, since=since, query=query, max_emails=limit)

    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for email in emails:
            f.write(json.dumps(asdict(email), ensure_ascii=False) + "\n")

    print(f"Saved {len(emails)} emails to {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "peek":
        return cmd_peek(args.limit, args.query)
    if args.command == "fetch":
        return cmd_fetch(args.since, args.limit, args.query, args.out)

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
