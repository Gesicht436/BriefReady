from __future__ import annotations

import unicodedata

from briefready.domain import (
    ClauseCoverage,
    ItemSource,
    Polarity,
    Status,
    compute_missing_slots,
    detect_deliverable_types,
    evaluate_claims,
    extract_rules_claims,
    normalize_text,
    split_clauses,
)


def _eval(text: str, claims: list[dict[str, object]]):
    norm = normalize_text(text)
    res = split_clauses(norm)
    items, coverage = evaluate_claims(res.clauses, claims, source=ItemSource.CLIENT_MESSAGE)
    return norm, res, items, coverage


def test_normalizer_and_unicode_offsets() -> None:
    # Decomposed "e\u0301" should normalize to NFC "é" (1 code point) + emoji safe
    raw = "Need a cafe\u0301 site \U0001f680\r\nAttachments: brand.pdf, copy.docx"
    norm = normalize_text(raw)
    assert "\r" not in norm
    assert unicodedata.is_normalized("NFC", norm)
    split = split_clauses(norm)
    assert split.files_mentioned == ["brand.pdf", "copy.docx"]
    assert len(split.clauses) == 1
    quote = "café site"
    assert norm[split.clauses[0].start : split.clauses[0].end].startswith("Need a café site")
    _, _, items, _ = _eval(
        raw,
        [{"clause_id": 1, "quote": quote, "slot": "deliverables", "polarity": "INCLUDE"}],
    )
    assert len(items) == 1
    assert norm[items[0].start : items[0].end] == quote


def test_splitter_keeps_decimals_abbreviations_and_commas() -> None:
    text = (
        "Build v2.0 with Mr. Patel, e.g. a dashboard, and a portal. Launch approx. Jun. 12; thanks!"
    )
    res = split_clauses(normalize_text(text))
    assert len(res.clauses) == 3
    assert "v2.0" in res.clauses[0].text
    assert "Mr. Patel" in res.clauses[0].text
    assert "e.g." in res.clauses[0].text
    assert "Jun. 12" in res.clauses[1].text
    assert res.clauses[2].text == "thanks!"


def test_gate_row_1_quote_not_in_clause_discarded() -> None:
    _, _, items, cov = _eval(
        "Build a website.",
        [{"clause_id": 1, "quote": "mobile app", "slot": "deliverables"}],
    )
    assert items == []
    assert cov[1] == ClauseCoverage.NOT_USED


def test_gate_row_2_duplicate_quote_in_clause_unclear() -> None:
    _, _, items, _ = _eval(
        "Add a blog and also plan a blog.",
        [{"clause_id": 1, "quote": "blog", "slot": "features"}],
    )
    assert len(items) == 1
    assert items[0].status == Status.UNCLEAR
    assert "more than once" in (items[0].reason or "")


def test_gate_row_3_quoted_reply_unclear() -> None:
    _, _, items, _ = _eval(
        "> Build a 5-page site.",
        [{"clause_id": 1, "quote": "5-page site", "slot": "deliverables"}],
    )
    assert items[0].status == Status.UNCLEAR
    assert "Quoted" in (items[0].reason or "")


def test_gate_row_4_question_vs_polite_request() -> None:
    _, _, q_items, _ = _eval(
        "Do we need a blog?",
        [{"clause_id": 1, "quote": "blog", "slot": "features"}],
    )
    assert q_items[0].status == Status.UNCLEAR
    assert "Question" in (q_items[0].reason or "")

    _, _, req_items, _ = _eval(
        "Could you build a contact form?",
        [{"clause_id": 1, "quote": "contact form", "slot": "features"}],
    )
    assert req_items[0].status == Status.CONFIRMED


def test_gate_row_5_non_answer_checked_before_negation_and_hedge() -> None:
    _, _, na_items, _ = _eval(
        "I don't know about the layout.",
        [{"clause_id": 1, "quote": "layout", "slot": "design_direction"}],
    )
    assert na_items[0].status == Status.UNCLEAR
    assert na_items[0].reason == "No decision given"

    _, _, h_items, _ = _eval(
        "Maybe a blog.",
        [{"clause_id": 1, "quote": "blog", "slot": "features"}],
    )
    assert h_items[0].status == Status.UNCLEAR
    assert "Hedged" in (h_items[0].reason or "")


def test_gate_row_6_condition_in_scope() -> None:
    _, _, items, _ = _eval(
        "If budget allows, we want a shop.",
        [{"clause_id": 1, "quote": "shop", "slot": "features"}],
    )
    assert items[0].status == Status.UNCLEAR
    assert "Conditional" in (items[0].reason or "")


def test_gate_row_7_negation_and_cue_scope_examples() -> None:
    # "I need a 5-page site and maybe a blog" -> site Confirmed; blog Unclear
    _, _, i1, _ = _eval(
        "I need a 5-page site and maybe a blog.",
        [
            {"clause_id": 1, "quote": "5-page site", "slot": "deliverables", "polarity": "INCLUDE"},
            {"clause_id": 1, "quote": "blog", "slot": "features", "polarity": "INCLUDE"},
        ],
    )
    by_q = {it.quote: it for it in i1}
    assert by_q["5-page site"].status == Status.CONFIRMED
    assert by_q["blog"].status == Status.UNCLEAR

    # "Maybe a blog and a shop" -> both Unclear
    _, _, i2, _ = _eval(
        "Maybe a blog and a shop.",
        [
            {"clause_id": 1, "quote": "blog", "slot": "features", "polarity": "INCLUDE"},
            {"clause_id": 1, "quote": "shop", "slot": "features", "polarity": "INCLUDE"},
        ],
    )
    assert all(it.status == Status.UNCLEAR for it in i2)

    # "We don't need a blog or a shop" -> both Confirmed exclusions (never confirms a blog!)
    _, _, i3, _ = _eval(
        "We don't need a blog or a shop.",
        [
            {"clause_id": 1, "quote": "blog", "slot": "features", "polarity": "EXCLUDE"},
            {"clause_id": 1, "quote": "shop", "slot": "features", "polarity": "EXCLUDE"},
        ],
    )
    assert all(it.status == Status.CONFIRMED and it.polarity == Polarity.EXCLUDE for it in i3)

    # "No blog, but add a gallery" -> blog excluded; gallery Confirmed
    _, _, i4, _ = _eval(
        "No blog, but add a gallery.",
        [
            {"clause_id": 1, "quote": "blog", "slot": "features", "polarity": "EXCLUDE"},
            {"clause_id": 1, "quote": "gallery", "slot": "features", "polarity": "INCLUDE"},
        ],
    )
    by_q4 = {it.quote: it for it in i4}
    assert by_q4["blog"].status == Status.CONFIRMED
    assert by_q4["blog"].polarity == Polarity.EXCLUDE
    assert by_q4["gallery"].status == Status.CONFIRMED
    assert by_q4["gallery"].polarity == Polarity.INCLUDE

    # Wrong INCLUDE polarity on negated item -> Unclear
    _, _, i5, _ = _eval(
        "We don't need a blog.",
        [{"clause_id": 1, "quote": "blog", "slot": "features", "polarity": "INCLUDE"}],
    )
    assert i5[0].status == Status.UNCLEAR


def test_gate_row_8_reference_and_row_9_attachment() -> None:
    _, _, r8, _ = _eval(
        "Make it like our competitor checkout flow.",
        [{"clause_id": 1, "quote": "checkout flow", "slot": "features"}],
    )
    assert r8[0].status == Status.UNCLEAR
    assert "past or external" in (r8[0].reason or "")

    _, _, r9, _ = _eval(
        "Pricing table details — see attached doc.",
        [{"clause_id": 1, "quote": "Pricing table", "slot": "features"}],
    )
    assert r9[0].status == Status.UNCLEAR
    assert "attachment" in (r9[0].reason or "")


def test_gate_row_10_vague_terms_and_row_11_relative_date() -> None:
    _, _, r10, _ = _eval(
        "Build a clean booking flow with some filters.",
        [
            {"clause_id": 1, "quote": "clean booking flow", "slot": "features"},
            {"clause_id": 1, "quote": "filters", "slot": "features"},
        ],
    )
    assert all(it.status == Status.UNCLEAR for it in r10)

    _, _, r11, _ = _eval(
        "Launch by next week.",
        [{"clause_id": 1, "quote": "next week", "slot": "dates"}],
    )
    assert r11[0].status == Status.UNCLEAR
    assert "Relative" in (r11[0].reason or "")


def test_gate_row_12_conflict_marks_both_unclear() -> None:
    _, _, items, _ = _eval(
        "Build a 5-page site. Actually make it a 8-page site.",
        [
            {"clause_id": 1, "quote": "5-page", "slot": "pages"},
            {"clause_id": 2, "quote": "8-page", "slot": "pages"},
        ],
    )
    assert len(items) == 2
    assert all(it.status == Status.UNCLEAR for it in items)
    assert all("Conflicts" in (it.reason or "") for it in items)


def test_gate_row_13_model_flags_can_only_lower_status() -> None:
    _, _, items, _ = _eval(
        "Add SSO login.",
        [{"clause_id": 1, "quote": "SSO login", "slot": "features", "asserted": False}],
    )
    assert items[0].status == Status.UNCLEAR


def test_phrase_exceptions_do_not_false_trigger() -> None:
    _, _, items, _ = _eval(
        "Deliver no later than 15 May with an optional field for notes.",
        [
            {"clause_id": 1, "quote": "15 May", "slot": "dates"},
            {"clause_id": 1, "quote": "notes", "slot": "features"},
        ],
    )
    assert all(it.status == Status.CONFIRMED for it in items)


def test_spec_canonical_modern_website_quickly() -> None:
    text = "Build a modern website quickly"
    norm = normalize_text(text)
    res = split_clauses(norm)
    claims = extract_rules_claims(res.clauses)
    items, _ = evaluate_claims(res.clauses, claims)
    by_slot = {(it.slot, it.quote.lower()): it for it in items}
    assert by_slot[("deliverables", "website")].status == Status.CONFIRMED
    assert by_slot[("design_direction", "modern")].status == Status.UNCLEAR
    assert by_slot[("dates", "quickly")].status == Status.UNCLEAR

    assert "website" in detect_deliverable_types(norm)
    covered = [it.slot for it in items]
    missing = compute_missing_slots(norm, covered)
    assert missing[:3] == ["features", "pages", "content_provider"]
    assert "definition_of_done" in missing


def test_rules_fallback_never_confirms_excluded_blog() -> None:
    norm = normalize_text("We don't need a blog.")
    res = split_clauses(norm)
    claims = extract_rules_claims(res.clauses)
    items, _ = evaluate_claims(res.clauses, claims)
    for it in items:
        if "blog" in it.quote.lower():
            assert it.polarity == Polarity.EXCLUDE


def test_rules_fallback_masks_no_later_than_and_captures_full_exclusion_phrase() -> None:
    norm = normalize_text("We don't need a shop or user logins. Launch no later than 15 May.")
    res = split_clauses(norm)
    claims = extract_rules_claims(res.clauses)
    items, _ = evaluate_claims(res.clauses, claims)
    quotes = {(it.polarity, it.quote.lower()) for it in items}
    assert (Polarity.EXCLUDE, "shop") in quotes
    assert (Polarity.EXCLUDE, "user logins") in quotes
    assert not any("later than" in q for _, q in quotes)
    assert (Polarity.INCLUDE, "15 may") in quotes
