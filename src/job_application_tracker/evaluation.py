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
