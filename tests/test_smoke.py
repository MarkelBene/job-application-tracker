"""Smoke test: proves the package imports and the CLI runs."""

from job_application_tracker import __version__
from job_application_tracker.cli import main


def test_version_is_set():
    assert __version__


def test_cli_without_command_shows_help(capsys):
    assert main([]) == 0
    assert "peek" in capsys.readouterr().out
