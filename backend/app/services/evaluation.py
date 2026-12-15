"""Reproducible metrics for externally verified historical-document ground truth."""
from __future__ import annotations

from difflib import SequenceMatcher


def _levenshtein(left: str, right: str) -> int:
    if len(left) > len(right):
        left, right = right, left
    previous = list(range(len(left) + 1))
    for row, char in enumerate(right, 1):
        current = [row]
        for column, other in enumerate(left, 1):
            current.append(min(
                current[-1] + 1,
                previous[column] + 1,
                previous[column - 1] + (char != other),
            ))
        previous = current
    return previous[-1]


def character_error_rate(predicted: str, expected: str) -> float | None:
    if expected == "":
        return None if predicted == "" else 1.0
    return round(_levenshtein(str(predicted), str(expected)) / max(len(str(expected)), 1), 6)


def word_error_rate(predicted: str, expected: str) -> float | None:
    predicted_words = str(predicted).split()
    expected_words = str(expected).split()
    if not expected_words:
        return None if not predicted_words else 1.0
    previous = list(range(len(predicted_words) + 1))
    for row, expected_word in enumerate(expected_words, 1):
        current = [row]
        for column, predicted_word in enumerate(predicted_words, 1):
            current.append(min(
                current[-1] + 1,
                previous[column] + 1,
                previous[column - 1] + (expected_word.casefold() != predicted_word.casefold()),
            ))
        previous = current
    return round(previous[-1] /
                 max(len(expected_words), 1), 6)


def field_metrics(rows: list[dict]) -> dict:
    """Rows: {field_id, predicted, expected, status}. Only explicit ground truth is scored."""
    tp = fp = fn = 0
    exact = 0
    normalized = 0
    missing = 0
    unsupported = 0
    scored = 0
    for row in rows:
        if "expected" not in row or row.get("ground_truth_verified") is not True:
            continue
        scored += 1
        predicted = row.get("predicted")
        expected = row["expected"]
        status = row.get("status", "missing")
        if status == "missing" or predicted is None:
            missing += 1
        if status == "unsupported":
            unsupported += 1
        if isinstance(predicted, str) and isinstance(expected, str):
            if predicted == expected:
                exact += 1
                tp += 1
            else:
                fp += 1
                if SequenceMatcher(None, predicted.casefold(), expected.casefold()).ratio() >= 0.90:
                    normalized += 1
        elif predicted == expected:
            exact += 1
            tp += 1
        else:
            fp += 1
        if expected is not None and (predicted is None or predicted != expected):
            fn += 1
    precision = round(tp / (tp + fp), 6) if tp + fp else None
    recall = round(tp / (tp + fn), 6) if tp + fn else None
    f1 = round(2 * precision * recall / (precision + recall), 6) if precision is not None and recall is not None and precision + recall else None
    return {
        "scored_field_count": scored,
        "exact_match_count": exact,
        "normalized_match_count": normalized,
        "missing_field_count": missing,
        "unsupported_field_count": unsupported,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }
