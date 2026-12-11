"""Smoke test: proves the package imports and the CLI runs."""

from job_email_organizer import __version__
from job_email_organizer.cli import main


def test_version_is_set():
    assert __version__


def test_cli_runs(capsys):
    assert main([]) == 0
    assert "installed" in capsys.readouterr().out
