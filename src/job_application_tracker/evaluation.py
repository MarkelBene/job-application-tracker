"""Measure how well a yes/no classifier (like the filter) matches hand-made labels."""

from dataclasses import dataclass, field


@dataclass
class Scores:
    true_positives: int = 0  # job email, kept           (correct)
    false_positives: int = 0  # not job, kept            (false alarm)
    false_negatives: int = 0  # job email, dropped       (miss: the costly mistake)
    true_negatives: int = 0  # not job, dropped          (correct)
    misses: list[str] = field(default_factory=list)
    false_alarms: list[str] = field(default_factory=list)

    @property
    def recall(self) -> float:
        """Of all real job emails, what share did we keep?"""
        found = self.true_positives + self.false_negatives
        return self.true_positives / found if found else 0.0

    @property
    def precision(self) -> float:
        """Of everything we kept, what share was really a job email?"""
        kept = self.true_positives + self.false_positives
        return self.true_positives / kept if kept else 0.0


def score(predictions: dict[str, bool], labels: dict[str, bool]) -> Scores:
    """Compare predictions with labels. Both map email ID -> is it a job email?

    Only IDs present in both are scored, so unlabelled emails are simply ignored.
    """
    scores = Scores()
    for email_id in predictions.keys() & labels.keys():
        predicted, actual = predictions[email_id], labels[email_id]
        if predicted and actual:
            scores.true_positives += 1
        elif predicted:
            scores.false_positives += 1
            scores.false_alarms.append(email_id)
        elif actual:
            scores.false_negatives += 1
            scores.misses.append(email_id)
        else:
            scores.true_negatives += 1
    return scores


# --- Field-level accuracy of the LLM extraction (step 9) -------------------------

FIELDS = ("email_type", "company", "role", "job_ref", "has_next_step", "deadline")


def normalize(text: str) -> str:
    """'Praktikant Produktmanagement (m/w/d)' -> 'praktikantproduktmanagementmwd'."""
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def same_text(expected: str | None, actual: str | None, lenient: bool) -> bool:
    """Compare two optional strings, ignoring case, spaces and punctuation.

    With `lenient`, one may contain the other ('Vela' vs 'Vela Assicurazioni'):
    both would let us match the application later, so neither is really wrong.
    """
    if expected is None or actual is None:
        return expected is None and actual is None
    e, a = normalize(expected), normalize(actual)
    return e == a or (lenient and bool(e) and bool(a) and (e in a or a in e))


def compare(expected: dict, actual) -> dict[str, bool]:
    """Which fields of one `EmailExtraction` match the expected answer.

    `next_step` is free text, so we only check that it is present when it should be.
    """
    deadline = actual.deadline.isoformat() if actual.deadline else None
    return {
        "email_type": actual.email_type.value == expected["email_type"],
        "company": same_text(expected["company"], actual.company, lenient=True),
        "role": same_text(expected["role"], actual.role, lenient=True),
        "job_ref": same_text(expected["job_ref"], actual.job_ref, lenient=False),
        "has_next_step": (actual.next_step is not None) == expected["has_next_step"],
        "deadline": deadline == expected["deadline"],
    }


@dataclass
class FieldScores:
    cases: int = 0
    fully_correct: int = 0  # every field right
    correct: dict[str, int] = field(default_factory=lambda: dict.fromkeys(FIELDS, 0))

    def accuracy(self, name: str) -> float:
        return self.correct[name] / self.cases if self.cases else 0.0

    @property
    def overall(self) -> float:
        return self.fully_correct / self.cases if self.cases else 0.0


def score_fields(comparisons: list[dict[str, bool]]) -> FieldScores:
    scores = FieldScores()
    for result in comparisons:
        scores.cases += 1
        scores.fully_correct += all(result.values())
        for name, ok in result.items():
            scores.correct[name] += ok
    return scores
