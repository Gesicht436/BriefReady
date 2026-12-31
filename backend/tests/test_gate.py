import pytest

from app.domain.gate import apply_gate
from briefready_ai.schema import Candidate


def candidate(text: str, quote: str | None, category: str = "feature") -> Candidate:
    return Candidate(id="p1", category=category, text=text, quote=quote)


def test_missing_quote_is_missing():
    point = apply_gate("Build a website.", candidate("website", None))

    assert point.status == "missing"


def test_quote_not_found_is_unclear():
    point = apply_gate("Build a website.", candidate("website", "make a website"))

    assert point.status == "unclear"


def test_negation_outside_quote_is_seen_in_whole_sentence():
    point = apply_gate(
        "We don't need a login page.",
        candidate("login page", "need a login page", "deliverable"),
    )

    assert point.status == "unclear"
    assert "negation" in point.reason


@pytest.mark.parametrize("warning", ["maybe", "if possible", "modern", "ASAP"])
def test_warning_words_in_surrounding_sentence_are_unclear(warning):
    request_text = f"Build a {warning} website."
    point = apply_gate(request_text, candidate("website", "website", "deliverable"))

    assert point.status == "unclear"


def test_candidate_cannot_add_meaningful_details():
    point = apply_gate(
        "Build a website.",
        candidate("website with payments", "website", "deliverable"),
    )

    assert point.status == "unclear"
    assert "adds meaningful" in point.reason


@pytest.mark.parametrize(
    ("request_text", "text", "quote"),
    [
        ("Build 3 pages.", "5 pages", "3 pages"),
        ("Launch in May.", "Launch in June", "Launch in May"),
    ],
)
def test_candidate_number_or_date_must_be_supported(request_text, text, quote):
    point = apply_gate(request_text, candidate(text, quote, "date"))

    assert point.status == "unclear"


def test_revision_in_another_sentence_is_unclear():
    request_text = "Launch in May. Actually, make it June."
    point = apply_gate(request_text, candidate("launch in May", "Launch in May", "date"))

    assert point.status == "unclear"
    assert "conflict" in point.reason


def test_negated_duplicate_in_another_sentence_is_unclear():
    request_text = "We need a login page. We do not need a login page."
    point = apply_gate(request_text, candidate("login page", "We need a login page", "deliverable"))

    assert point.status == "unclear"


def test_supported_specific_candidate_is_confirmed():
    point = apply_gate("Build a website.", candidate("website", "website", "deliverable"))

    assert point.status == "confirmed"
    assert point.reason