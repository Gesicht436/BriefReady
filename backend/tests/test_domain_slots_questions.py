from __future__ import annotations

import pytest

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
from briefready.domain.slots import (
    SLOT_ORDER,
    compute_missing_slots,
    detect_deliverable_types,
    relevant_slots_for_text,
)

# ---------- Slots ----------


def test_detect_deliverable_types_single_and_combined() -> None:
    assert detect_deliverable_types("Build a landing page") == ["website"]
    assert detect_deliverable_types("Create a clinic dashboard") == ["app"]
    assert detect_deliverable_types("Design a logo and flyer") == ["design"]
    assert detect_deliverable_types("Write a blog post") == ["writing"]
    assert detect_deliverable_types("Help with my idea") == []
    combined = detect_deliverable_types("Build a website, mobile app, logo, and article")
    assert combined == ["website", "app", "design", "writing"]


@pytest.mark.parametrize(
    "text",
    [
        "Build a website with budget 10k",
        "Build a website for $500",
        "Build a website for ₹15,000",
        "Build a website for £400",
        "Build a website for €800",
        "Build a website for 500 USD",
        "Build a website for 15000 INR",
        "Build a website for Rs. 5000",
    ],
)
def test_relevant_slots_includes_budget_on_word_or_currency_symbol(text: str) -> None:
    assert "budget" in relevant_slots_for_text(text)


def test_relevant_slots_omits_budget_when_unmentioned_and_other_never_missing() -> None:
    slots = relevant_slots_for_text("Build a website")
    assert "budget" not in slots
    assert "other" not in slots
    assert slots == [
        "deliverables",
        "features",
        "pages",
        "content_provider",
        "dates",
        "definition_of_done",
        "goal",
        "constraints",
        "responsibilities",
        "design_direction",
        "hosting_upkeep",
    ]
    assert "budget" in relevant_slots_for_text("Build a website", mentioned_slots=["budget"])
    missing = compute_missing_slots("Build a website", ["deliverables", "other"])
    assert "deliverables" not in missing
    assert "other" not in missing


# ---------- Questions & options ----------


def test_unresolved_slots_follow_spec_order_and_keep_unclear_even_if_confirmed() -> None:
    ordered = unresolved_slots_in_order(
        missing_slots=["hosting_upkeep", "definition_of_done", "content_provider", "features"],
        unclear_slots=["dates", "design_direction", "pages", "deliverables"],
        confirmed_slots=["pages", "deliverables"],
    )
    assert ordered == [
        "deliverables",
        "features",
        "pages",
        "content_provider",
        "dates",
        "definition_of_done",
        "design_direction",
        "hosting_upkeep",
    ]


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Logo design (USD 300)", "Logo design"),
        ("5 pages ($500)", "5 pages"),
        ("1 page ₹15,000", "1 page"),
        ("Full kit £1,200.50", "Full kit"),
        ("Retainer EUR 900", "Retainer"),
        ("Setup Rs. 4,500", "Setup"),
        ("Banner 800 INR", "Banner"),
    ],
)
def test_strip_prices_prefix_and_suffix_currencies(raw: str, expected: str) -> None:
    assert strip_prices(raw) == expected


def test_is_option_concrete_ranges_either_or_vague_and_word_boundaries() -> None:
    assert is_option_concrete("Within 1 month") is True
    assert is_option_concrete("5 pages") is True
    # "about" / "around" inside normal words or page names must NOT falsely mark open
    assert is_option_concrete("Layout about page") is True
    assert is_option_concrete("Turnaround in 5 days") is True
    # Ranges (hyphen, en-dash, "to")
    assert is_option_concrete("3-5 pages") is False
    assert is_option_concrete("3\u20135 pages") is False
    assert is_option_concrete("About 8 to 10 pages") is False
    # Either / or
    assert is_option_concrete("Web app or dashboard") is False
    assert is_option_concrete("Either email or phone") is False
    # Vague / open markers
    assert is_option_concrete("Clean and minimal") is False
    assert is_option_concrete("Deliver quickly") is False
    assert is_option_concrete("Flexible / another date") is False
    assert is_option_concrete("Approx 2 weeks") is False
    assert is_option_concrete("   ") is False


def test_sanitize_options_dedupes_removes_reserved_caps_at_four() -> None:
    opts = sanitize_options(
        [
            {"label": "5 pages ($500)"},
            {"label": "5 pages"},
            {"label": "Something else"},
            {"label": "Not sure"},
            {"label": "   "},
            {"label": "1 page ₹15,000"},
            {"label": "3\u20135 pages"},
            {"label": "Blog or portfolio"},
            {"label": "10 pages"},
        ]
    )
    assert len(opts) == 4
    assert [o.label for o in opts] == ["5 pages", "1 page", "3\u20135 pages", "Blog or portfolio"]
    assert [o.concrete for o in opts] == [True, True, False, False]


@pytest.mark.parametrize("slot", SLOT_ORDER)
def test_static_question_library_covers_all_13_slots(slot: str) -> None:
    q = static_question_for_slot(slot, rank=0, client_quote="sample phrase")
    assert isinstance(q, DraftedQuestion)
    assert q.slot == slot
    assert 2 <= len(q.options) <= 4
    # No duplicate normalized option labels and no reserved choices
    norms = [o.label.lower() for o in q.options]
    assert len(norms) == len(set(norms))
    assert "something else" not in norms
    assert "not sure" not in norms


def test_evaluate_typed_answer_edge_cases() -> None:
    # Empty / control chars only -> empty list
    norm_e, empty = evaluate_typed_answer("features", "  \x00  ")
    assert norm_e == "" and empty == []

    # Exclusions
    for phrase, expected_q in [
        ("no blog", "blog"),
        ("without a shop", "shop"),
        ("don't need user logins", "user logins"),
        ("do not include payments.", "payments"),
    ]:
        _, items = evaluate_typed_answer("features", phrase)
        assert len(items) == 1
        assert items[0].polarity == Polarity.EXCLUDE
        assert items[0].status == Status.CONFIRMED
        assert items[0].quote == expected_q

    # Bare negative answers -> Unclear
    for bare in ("no", "None.", "n/a", "NA", "nope!", "nothing"):
        _, items = evaluate_typed_answer("features", bare)
        assert len(items) == 1
        assert items[0].status == Status.UNCLEAR

    # Non-answer -> Unclear
    _, na = evaluate_typed_answer("design_direction", "up to you")
    assert len(na) == 1 and na[0].status == Status.UNCLEAR

    # Hedged -> Unclear
    _, hedged = evaluate_typed_answer("features", "maybe a gallery")
    assert len(hedged) == 1 and hedged[0].status == Status.UNCLEAR

    # Concrete -> Confirmed
    _, ok = evaluate_typed_answer("pages", "5 pages")
    assert len(ok) == 1 and ok[0].status == Status.CONFIRMED

    # Multi-clause typed answer
    _, multi = evaluate_typed_answer("features", "Include gallery. No blog.")
    assert len(multi) == 2
    assert {(it.polarity, it.status) for it in multi} == {
        (Polarity.INCLUDE, Status.CONFIRMED),
        (Polarity.EXCLUDE, Status.CONFIRMED),
    }


def test_find_contradicted_item_ids_pages_dates_and_polarity() -> None:
    existing = [
        {"id": "p1", "slot": "pages", "quote": "5-page", "polarity": "INCLUDE"},
        {"id": "d1", "slot": "dates", "quote": "15 May", "polarity": "INCLUDE"},
        {"id": "f1", "slot": "features", "quote": "blog", "polarity": "EXCLUDE"},
    ]
    assert find_contradicted_item_ids("pages", "8 pages", Polarity.INCLUDE, existing) == ["p1"]
    assert find_contradicted_item_ids("pages", "5 pages", Polarity.INCLUDE, existing) == []
    assert find_contradicted_item_ids("dates", "20 June", Polarity.INCLUDE, existing) == ["d1"]
    assert find_contradicted_item_ids("dates", "15 may", Polarity.INCLUDE, existing) == []
    assert find_contradicted_item_ids("features", "blog", Polarity.INCLUDE, existing) == ["f1"]
    assert find_contradicted_item_ids("features", "gallery", Polarity.INCLUDE, existing) == []
