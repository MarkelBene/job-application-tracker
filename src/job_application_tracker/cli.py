"""Command-line entry point.

Examples:
    job-tracker peek
    job-tracker peek --limit 50 --query "applying"
    job-tracker fetch --since 2026-09-01 --limit 200
    job-tracker filter --labels data/labels.jsonl
    job-tracker extract --limit 10
    job-tracker evaluate
    job-tracker build
    job-tracker export
    job-tracker run           (all of the above that need Gmail, in order)
    job-tracker demo          (a spreadsheet from made-up data: no setup needed)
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

    ext = sub.add_parser("extract", help="Use the LLM to extract company, role, status per email.")
    ext.add_argument("--input", type=Path, default=Path("data/job_emails.jsonl"))
    ext.add_argument("--out", type=Path, default=Path("data/extractions.jsonl"))
    ext.add_argument("--limit", type=int, default=None, help="Only process this many new emails.")

    ev = sub.add_parser("evaluate", help="Score the LLM on a labelled test set of sample emails.")
    ev.add_argument("--cases", type=Path, default=Path("tests/fixtures/eval_emails.jsonl"))

    bld = sub.add_parser("build", help="Merge extracted emails into applications (SQLite).")
    bld.add_argument("--emails", type=Path, default=Path("data/job_emails.jsonl"))
    bld.add_argument("--extractions", type=Path, default=Path("data/extractions.jsonl"))
    bld.add_argument("--db", type=Path, default=Path("data/tracker.db"))
    bld.add_argument(
        "--fresh", action="store_true", help="Delete the database and rebuild from scratch."
    )

    exp = sub.add_parser("export", help="Write the tracker to a formatted .xlsx spreadsheet.")
    exp.add_argument("--db", type=Path, default=Path("data/tracker.db"))
    exp.add_argument("--out", type=Path, default=Path("data/applications.xlsx"))
    exp.add_argument(
        "--theme", default="lavender", choices=["lavender", "blush", "navy"], help="Colour theme."
    )

    run = sub.add_parser("run", help="Update everything: fetch, filter, extract, build, export.")
    run.add_argument("--since", help="YYYY-MM-DD. Defaults to SINCE_DATE from .env.")
    run.add_argument("--theme", default="lavender", choices=["lavender", "blush", "navy"])

    demo = sub.add_parser("demo", help="Write a spreadsheet from made-up data (no Gmail needed).")
    demo.add_argument("--out", type=Path, default=Path("data/demo.xlsx"))
    demo.add_argument("--theme", default="lavender", choices=["lavender", "blush", "navy"])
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


def cmd_extract(input_path: Path, out: Path, limit: int | None) -> int:
    from job_application_tracker.extraction import ExtractionError, extract

    backend = make_backend_from_settings()

    emails = read_jsonl(input_path)
    done = load_saved_ids(out)  # resumable, like `fetch`
    todo = [e for e in emails if e["id"] not in done][:limit]
    print(f"{len(done)} already extracted; extracting {len(todo)} with {backend.model}...")

    failures = 0
    with out.open("a", encoding="utf-8") as f:
        for n, email in enumerate(todo, start=1):
            try:
                result = extract(
                    backend, email["sender"], email["subject"], email["date"], email["body"]
                )
            except ExtractionError as error:
                failures += 1
                print(f"  ! skipped {email['subject'][:50]!r}: {error}")
                continue
            row = {"id": email["id"], **result.model_dump(mode="json")}
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            print(f"  [{n}/{len(todo)}] {result.email_type.value:<12} "
                  f"{result.company or '-':<20} {email['subject'][:45]}")  # fmt: skip

    print(f"Done. {len(todo) - failures} saved to {out}, {failures} failed (rerun to retry).")
    return 0


def make_backend_from_settings():
    from job_application_tracker.config import load_settings
    from job_application_tracker.llm import make_backend

    s = load_settings()  # also puts the API keys from .env into the environment
    return make_backend(s.llm_provider, s.llm_model, s.llm_base_url, s.llm_api_key)


def run_evaluation(backend, cases: list[dict]) -> int:
    """Extract every test case, print what went wrong, then the score per field."""
    from job_application_tracker.evaluation import FIELDS, compare, score_fields
    from job_application_tracker.extraction import ExtractionError, extract

    comparisons = []
    for case in cases:
        email, expected = case["email"], case["expected"]
        try:
            actual = extract(
                backend, email["sender"], email["subject"], email["date"], email["body"]
            )
        except ExtractionError as error:
            print(f"  x {case['name']}: no answer ({error})")
            comparisons.append(dict.fromkeys(FIELDS, False))
            continue
        result = compare(expected, actual)
        comparisons.append(result)
        wrong = [name for name, ok in result.items() if not ok]
        if not wrong:
            print(f"  ok {case['name']}")
            continue
        got = actual.model_dump(mode="json")
        got["has_next_step"] = actual.next_step is not None
        details = ", ".join(f"{n}: expected {expected[n]!r}, got {got[n]!r}" for n in wrong)
        print(f"  x {case['name']}: {details}")

    scores = score_fields(comparisons)
    print(f"\nModel: {backend.model}   Cases: {scores.cases}")
    for name in FIELDS:
        print(f"  {name:<14} {scores.accuracy(name):6.1%}")
    print(f"  {'all fields':<14} {scores.overall:6.1%}  (emails with every field right)")
    return 0


def cmd_evaluate(cases_path: Path) -> int:
    backend = make_backend_from_settings()
    cases = read_jsonl(cases_path)
    print(f"Evaluating {backend.model} on {len(cases)} test emails...")
    return run_evaluation(backend, cases)


def cmd_build(emails_path: Path, extractions_path: Path, db: Path, fresh: bool) -> int:
    from job_application_tracker.config import load_settings
    from job_application_tracker.models import EmailExtraction
    from job_application_tracker.pipeline import build
    from job_application_tracker.storage import Store

    if fresh and db.exists():
        db.unlink()
    emails = read_jsonl(emails_path)
    extractions = {}
    for row in read_jsonl(extractions_path):
        email_id = row.pop("id")
        extractions[email_id] = EmailExtraction.model_validate(row)

    my_email = load_settings().my_email
    if not my_email:
        print("Tip: set MY_EMAIL in .env so your own replies clear an application's next step.")
    with Store(db) as store:
        report = build(store, emails, extractions, my_email)
        applications = store.applications()

    print(f"{report.processed} new emails processed, {report.already_done} already done.")
    print(f"  {report.created} new applications, {report.updated} emails merged into existing "
          f"ones, {report.unlinked} not linked to any application.")  # fmt: skip
    if report.reasons:
        print("  matched by: " + ", ".join(f"{k} {v}" for k, v in sorted(report.reasons.items())))
    if report.not_extracted:
        print(f"  {report.not_extracted} emails have no extraction yet: run `job-tracker extract`.")

    print(f"\n{len(applications)} applications in {db}:")
    for app in applications:
        print(f"  {app.last_update}  {app.status.value:<10}  {app.company[:22]:<22}  "
              f"{(app.role or '-')[:45]}")  # fmt: skip
    return 0


def cmd_export(db: Path, out: Path, theme: str) -> int:
    from job_application_tracker.export import write_xlsx
    from job_application_tracker.storage import Store

    if not db.exists():
        print(f"No database at {db}: run `job-tracker build` first.")
        return 1
    with Store(db) as store:
        applications = store.applications()
    try:
        write_xlsx(applications, out, theme=theme)
    except PermissionError:
        print(f"Can't write {out}: is it open in Excel? Close it and try again.")
        return 1
    print(f"Wrote {len(applications)} applications to {out}")
    return 0


def cmd_run(since: str | None, theme: str) -> int:
    """The whole pipeline with the default file names. Every step skips work already done,
    so running it again only processes new emails (and only pays the LLM for those)."""
    data = Path("data")
    steps = [
        ("1/5 Fetch", lambda: cmd_fetch(since, None, "", data / "emails.jsonl", False)),
        ("2/5 Filter", lambda: cmd_filter(data / "emails.jsonl", data / "job_emails.jsonl", None)),
        ("3/5 Extract", lambda: cmd_extract(data / "job_emails.jsonl", data / "extractions.jsonl", None)),
        ("4/5 Build", lambda: cmd_build(data / "job_emails.jsonl", data / "extractions.jsonl",
                                        data / "tracker.db", False)),
        ("5/5 Export", lambda: cmd_export(data / "tracker.db", data / "applications.xlsx", theme)),
    ]  # fmt: skip
    for title, step in steps:
        print(f"\n== {title}")
        if step() != 0:
            print(f"Stopped at '{title}'. Fix the problem above and run again.")
            return 1
    return 0


def cmd_demo(out: Path, theme: str) -> int:
    from job_application_tracker.demo import demo_applications
    from job_application_tracker.export import write_xlsx

    applications = demo_applications()
    write_xlsx(applications, out, theme=theme)
    print(f"Wrote {len(applications)} made-up applications to {out}. Open it to have a look!")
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
    if args.command == "extract":
        return cmd_extract(args.input, args.out, args.limit)
    if args.command == "evaluate":
        return cmd_evaluate(args.cases)
    if args.command == "build":
        return cmd_build(args.emails, args.extractions, args.db, args.fresh)
    if args.command == "export":
        return cmd_export(args.db, args.out, args.theme)
    if args.command == "run":
        return cmd_run(args.since, args.theme)
    if args.command == "demo":
        return cmd_demo(args.out, args.theme)

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
