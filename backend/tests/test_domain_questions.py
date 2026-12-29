from __future__ import annotations

from briefready.domain.models import Polarity, Status
from briefready.domain.questions import (
    DraftedQuestion,
    evaluate_typed_answer,
    find_contradicted_item_ids,
    is_option_concrete,
    sanitize_options,
    static_question_for_slot,
    strip_prices,
    unresolved_slots_in_order,
)


def test_unresolved_slots_follow_spec_order() -> None:
    ordered = unresolved_slots_in_order(
        missing_slots=["hosting_upkeep", "definition_of_done", "content_provider", "features"],
        unclear_slots=["dates", "design_direction", "pages"],
    )
    assert ordered == [
        "features",
        "pages",
        "content_provider",
        "dates",
        "definition_of_done",
        "design_direction",
        "hosting_upkeep",
    ]


def test_sanitize_options_strips_prices_dedupes_and_caps_at_four() -> None:
    opts = sanitize_options(
        [
            {"label": "5 pages ($500)"},
            {"label": "5 pages"},
            {"label": "Something else"},
            {"label": "Not sure"},
            {"label": "1 page ₹15,000"},
            {"label": "3\u20135 pages"},
            {"label": "Blog or portfolio"},
            {"label": "10 pages"},
        ]
    )
    assert len(opts) == 4
    assert [o.label for o in opts] == ["5 pages", "1 page", "3\u20135 pages", "Blog or portfolio"]
    assert opts[0].concrete is True
    assert opts[1].concrete is True
    assert opts[2].concrete is False  # range
    assert opts[3].concrete is False  # either/or


def test_strip_prices_and_concreteness() -> None:
    assert strip_prices("Logo design (USD 300)") == "Logo design"
    assert is_option_concrete("Within 1 month") is True
    assert is_option_concrete("Clean and minimal") is False  # vague term
    assert is_option_concrete("About 5 pages") is False  # open marker


def test_static_question_library_produces_2_to_4_options() -> None:
    q = static_question_for_slot("design_direction", rank=0, client_quote="modern")
    assert isinstance(q, DraftedQuestion)
    assert '"modern"' in q.body
    assert 2 <= len(q.options) <= 4
    assert any(o.visual_key == "style_minimal" for o in q.options)


def test_typed_answer_gate_rules() -> None:
    # Exclusion
    _, exc_items = evaluate_typed_answer("features", "no blog")
    assert len(exc_items) == 1
    assert exc_items[0].polarity == Polarity.EXCLUDE
    assert exc_items[0].status == Status.CONFIRMED

    # Bare "no" -> Unclear
    _, bare_items = evaluate_typed_answer("features", "no")
    assert len(bare_items) == 1
    assert bare_items[0].status == Status.UNCLEAR

    # Non-answer -> Unclear
    _, na_items = evaluate_typed_answer("design_direction", "you decide")
    assert len(na_items) == 1
    assert na_items[0].status == Status.UNCLEAR

    # Concrete typed answer -> Confirmed
    _, ok_items = evaluate_typed_answer("pages", "5 pages")
    assert len(ok_items) == 1
    assert ok_items[0].status == Status.CONFIRMED


def test_contradiction_detection() -> None:
    existing = [
        {"id": "item-1", "slot": "pages", "quote": "5-page", "polarity": "INCLUDE"},
        {"id": "item-2", "slot": "features", "quote": "blog", "polarity": "EXCLUDE"},
    ]
    assert find_contradicted_item_ids("pages", "8 pages", Polarity.INCLUDE, existing) == ["item-1"]
    assert find_contradicted_item_ids("features", "blog", Polarity.INCLUDE, existing) == ["item-2"]
    assert find_contradicted_item_ids("pages", "5 pages", Polarity.INCLUDE, existing) == []
