"""Tests for parsing.py, using small fake Gmail payloads."""

import base64

from job_application_tracker.parsing import (
    decode_base64url,
    extract_body,
    html_to_text,
    internal_date_to_iso,
)


def encode(text: str) -> str:
    """Encode like Gmail does: base64url, padding stripped."""
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def part(mime_type: str, text: str = "", **extra) -> dict:
    body = {"data": encode(text)} if text else {}
    return {"mimeType": mime_type, "body": body, **extra}


def test_decode_handles_missing_padding():
    assert decode_base64url(encode("Hi!")) == "Hi!"


def test_single_plain_text_email():
    assert extract_body(part("text/plain", "  Thanks for applying.  ")) == "Thanks for applying."


def test_prefers_plain_over_html():
    payload = {
        "mimeType": "multipart/alternative",
        "parts": [part("text/html", "<p>HTML version</p>"), part("text/plain", "Plain version")],
    }
    assert extract_body(payload) == "Plain version"


def test_falls_back_to_html_when_no_plain_text():
    payload = {
        "mimeType": "multipart/alternative",
        "parts": [part("text/html", "<p>Hello&nbsp;there</p>")],
    }
    assert extract_body(payload) == "Hello there"


def test_finds_text_nested_next_to_attachment():
    payload = {
        "mimeType": "multipart/mixed",
        "parts": [
            {
                "mimeType": "multipart/alternative",
                "parts": [part("text/plain", "Interview invite")],
            },
            {"mimeType": "application/pdf", "filename": "cv.pdf", "body": {"attachmentId": "x"}},
        ],
    }
    assert extract_body(payload) == "Interview invite"


def test_ignores_text_attachments():
    payload = {
        "mimeType": "multipart/mixed",
        "parts": [
            part("text/plain", "notes", filename="notes.txt"),
            part("text/html", "<b>Body</b>"),
        ],
    }
    assert extract_body(payload) == "Body"


def test_empty_email_returns_empty_string():
    assert extract_body({"mimeType": "multipart/mixed", "parts": []}) == ""


def test_html_to_text_removes_style_and_keeps_lines():
    raw = "<style>p{color:red}</style><p>Dear Markel,</p><p>Unfortunately&#8230;</p>"
    assert html_to_text(raw) == "Dear Markel,\nUnfortunately…"


def test_internal_date_to_iso():
    assert internal_date_to_iso("1765537200000") == "2025-12-12T11:00:00+00:00"
