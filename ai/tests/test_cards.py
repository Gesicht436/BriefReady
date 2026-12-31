from briefready_ai.cards import suggest_cards
from briefready_ai.schema import Candidate


def test_suggest_cards_returns_two_to_four_explicit_choices_for_vague_points():
    point = Candidate(
        id="p1",
        category="constraint",
        text="Modern website",
        quote="a modern website",
    )

    suggestions = suggest_cards([point])

    assert len(suggestions) == 1
    assert suggestions[0].point_id == "p1"
    assert 2 <= len(suggestions[0].options) <= 4


def test_suggest_cards_ignores_specific_points():
    point = Candidate(
        id="p2",
        category="feature",
        text="Contact form",
        quote="include a contact form",
    )

    assert suggest_cards([point]) == []