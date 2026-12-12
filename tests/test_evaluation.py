from job_application_tracker.evaluation import score


def test_score_counts_each_outcome():
    predictions = {"a": True, "b": True, "c": False, "d": False, "unlabelled": True}
    labels = {"a": True, "b": False, "c": True, "d": False}

    s = score(predictions, labels)

    assert (s.true_positives, s.false_positives, s.false_negatives, s.true_negatives) == (
        1,
        1,
        1,
        1,
    )
    assert s.misses == ["c"] and s.false_alarms == ["b"]
    assert s.recall == 0.5 and s.precision == 0.5


def test_empty_scores_do_not_divide_by_zero():
    s = score({}, {})
    assert s.recall == 0.0 and s.precision == 0.0
