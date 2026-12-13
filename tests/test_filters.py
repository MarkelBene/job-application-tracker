"""Tests for the rule-based filter. Every email here is made up."""

import pytest

from job_application_tracker.filters import classify, sender_domain


@pytest.mark.parametrize(
    "sender, subject, body",
    [
        # ATS sender, vague subject (typical Workday rejection)
        ("acme@myworkday.com", "Update: your job application", ""),
        ("Acme Hiring Team <no-reply@ashbyhq.com>", "A quick update", ""),
        # recruiter in the sender name or address
        ("Acme Worldwide Recruiting <noreply@acme.com>", "Hello from Acme", ""),
        ("careers@acme.com", "GDPR notification", ""),
        # application keywords in different languages
        ("noreply@acme.com", "Thank you for applying to Acme!", ""),
        ("noreply@acme.es", "Hemos recibido su solicitud", ""),
        ("noreply@acme.de", "Deine Bewerbung bei Acme", ""),
        ("noreply@acme.it", "Feedback sulla tua candidatura", ""),
        ("Jane Doe <jane@acme.com>", "Interview with Acme", ""),
        # job signal only in the body
        ("Jane Doe <jane@acme.com>", "Quick note", "Hi, thank you for applying to Acme. We..."),
    ],
)
def test_job_emails_are_kept(sender, subject, body):
    assert classify(sender, subject, body).is_job


@pytest.mark.parametrize(
    "sender, subject, body",
    [
        ("Shop <orders@shop.com>", "Your order has shipped", "Track your parcel here."),
        ("Friend <friend@gmail.com>", "Dinner on Friday?", "Are you free?"),
        # job alerts look job-related but are not applications
        ("LinkedIn <jobs-noreply@linkedin.com>", "Markel, solicita ya el empleo de PM en Acme", ""),
        ("careers-noreply@acme.com", "New job(s) match your search", ""),
    ],
)
def test_non_job_emails_are_dropped(sender, subject, body):
    assert not classify(sender, subject, body).is_job


def test_body_phrase_only_checked_near_the_top():
    body = "Newsletter. " * 200 + "thank you for applying"
    assert not classify("news@site.com", "Weekly digest", body).is_job


def test_reason_explains_decision():
    assert classify("x@myworkday.com", "Hi", "").reason == "ATS sender: myworkday.com"


def test_sender_domain():
    assert sender_domain("Acme Workday <acme@myworkday.com>") == "myworkday.com"
    assert sender_domain("no address") == ""
