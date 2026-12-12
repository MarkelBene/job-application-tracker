"""Command-line entry point.

Examples:
    job-tracker peek
    job-tracker peek --limit 50 --query "applying"
    job-tracker fetch --since 2026-09-01 --limit 200
    job-tracker filter --labels data/labels.jsonl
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
    fetch.add_argument(
        "--fresh", action="store_true", help="Delete the output file and start over."
    )

    filt = sub.add_parser("filter", help="Keep only job-related emails (rule-based).")
    filt.add_argument("--input", type=Path, default=Path("data/emails.jsonl"))
    filt.add_argument("--out", type=Path, default=Path("data/job_emails.jsonl"))
    filt.add_argument("--labels", type=Path, help="Optional hand labels: print recall/precision.")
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


def load_saved_ids(path: Path) -> set[str]:
    """IDs of emails already in a JSONL file (empty if the file doesn't exist yet)."""
    if not path.exists():
        return set()
    with path.open(encoding="utf-8") as f:
        return {json.loads(line)["id"] for line in f if line.strip()}


def cmd_fetch(since: str | None, limit: int | None, query: str, out: Path, fresh: bool) -> int:
    from job_application_tracker.config import load_settings
    from job_application_tracker.gmail_client import get_service, iter_emails

    settings = load_settings()
    service = get_service(settings.credentials_path, settings.token_path)
    since = since or settings.since_date

    out.parent.mkdir(parents=True, exist_ok=True)
    if fresh and out.exists():
        out.unlink()
    saved = load_saved_ids(out)
    if saved:
        print(f"{len(saved)} emails already in {out}; only new ones will be downloaded.")

    print(f"Fetching emails since {since}...")
    count = 0
    with out.open("a", encoding="utf-8") as f:  # "a" = append, keep what's there
        for email in iter_emails(service, since, query, max_emails=limit, skip_ids=saved):
            f.write(json.dumps(asdict(email), ensure_ascii=False) + "\n")
            f.flush()  # make sure it's on disk now, not just in memory
            count += 1
            if count % 50 == 0:
                print(f"  ...{count} new emails saved")

    print(f"Done: {count} new emails saved to {out} ({len(saved) + count} in total).")
    return 0


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def cmd_filter(input_path: Path, out: Path, labels_path: Path | None) -> int:
    from job_application_tracker.evaluation import score
    from job_application_tracker.filters import classify

    emails = read_jsonl(input_path)
    results = {e["id"]: classify(e["sender"], e["subject"], e["body"]) for e in emails}
    kept = [e for e in emails if results[e["id"]].is_job]

    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for email in kept:
            f.write(json.dumps(email, ensure_ascii=False) + "\n")
    print(f"Kept {len(kept)} of {len(emails)} emails as job-related -> {out}")

    if labels_path:
        labels = {row["id"]: row["is_job"] for row in read_jsonl(labels_path)}
        scores = score({i: r.is_job for i, r in results.items()}, labels)
        by_id = {e["id"]: e for e in emails}
        print(f"\nRecall    {scores.recall:6.1%}  (job emails kept)")
        print(f"Precision {scores.precision:6.1%}  (kept emails that are really job emails)")
        for title, ids in [("Misses", scores.misses), ("False alarms", scores.false_alarms)]:
            print(f"\n{title} ({len(ids)}):")
            for email_id in ids:
                email = by_id[email_id]
                print(f"  {email['subject'][:60]:<60}  [{results[email_id].reason}]")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "peek":
        return cmd_peek(args.limit, args.query)
    if args.command == "fetch":
        return cmd_fetch(args.since, args.limit, args.query, args.out, args.fresh)
    if args.command == "filter":
        return cmd_filter(args.input, args.out, args.labels)

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
