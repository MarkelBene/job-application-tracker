"""Command-line entry point.

Examples:
    job-tracker peek
    job-tracker peek --limit 50 --query "applying"
"""

import argparse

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
    return parser


def cmd_peek(limit: int, query: str) -> int:
    # Imported here so `job-tracker --help` works even before Google setup.
    from job_application_tracker.config import load_settings
    from job_application_tracker.gmail_client import get_service, list_recent

    settings = load_settings()
    service = get_service(settings.credentials_path, settings.token_path)
    for email in list_recent(service, limit=limit, query=query):
        print(f"{email.date[:16]:<16}  {email.sender[:30]:<30}  {email.subject}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "peek":
        return cmd_peek(args.limit, args.query)

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
