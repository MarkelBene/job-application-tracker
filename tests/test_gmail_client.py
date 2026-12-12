"""Tests for gmail_client.py that use a fake Gmail service instead of the real API."""

from unittest.mock import MagicMock

from job_application_tracker.gmail_client import build_query, list_message_ids


def fake_service(pages: list[dict]) -> MagicMock:
    """A stand-in for the Gmail client whose `list().execute()` returns `pages` in order."""
    service = MagicMock()
    service.users().messages().list().execute.side_effect = pages
    return service


def test_build_query_converts_date_format():
    assert build_query("2026-09-01") == "after:2026/09/01"
    assert build_query("2026-09-01", "from:linkedin") == "after:2026/09/01 from:linkedin"


def test_follows_next_page_token():
    service = fake_service(
        [
            {"messages": [{"id": "a"}, {"id": "b"}], "nextPageToken": "page2"},
            {"messages": [{"id": "c"}]},
        ]
    )
    assert list_message_ids(service, "after:2026/09/01") == ["a", "b", "c"]


def test_stops_at_max_emails():
    service = fake_service(
        [
            {"messages": [{"id": "a"}, {"id": "b"}], "nextPageToken": "page2"},
            {"messages": [{"id": "c"}]},
        ]
    )
    assert list_message_ids(service, "q", max_emails=1) == ["a"]


def test_no_results():
    assert list_message_ids(fake_service([{}]), "q") == []


def test_iter_emails_skips_already_saved_ids(monkeypatch):
    from job_application_tracker import gmail_client

    service = fake_service([{"messages": [{"id": "a"}, {"id": "b"}, {"id": "c"}]}])
    downloaded = []
    monkeypatch.setattr(gmail_client, "get_email", lambda svc, mid: downloaded.append(mid) or mid)

    result = list(gmail_client.iter_emails(service, "2026-09-01", skip_ids={"b"}))

    assert result == ["a", "c"]
    assert downloaded == ["a", "c"]  # "b" was never requested from Gmail
