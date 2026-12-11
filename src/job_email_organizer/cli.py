"""Command-line entry point.

Run with `job-tracker --help` once the package is installed.
"""

import argparse

from job_email_organizer import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="job-tracker",
        description="Build a job-application tracker from your Gmail inbox.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    parser.parse_args(argv)
    print("job-tracker is installed. Commands are coming soon.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
