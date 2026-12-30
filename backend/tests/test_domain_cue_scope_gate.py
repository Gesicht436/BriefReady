from __future__ import annotations

import pytest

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
from briefready.domain.cue_scope import compute_scope_for_span, segment_clause


def _eval(
    text: str, claims: list[dict[str, object]], source: ItemSource = ItemSource.CLIENT_MESSAGE
):
    norm = normalize_text(text)
    res = split_clauses(norm)
    items, coverage = evaluate_claims(res.clauses, claims, source=source)
    return norm, res, items, coverage


# ---------- Cue scope mechanics ----------


def test_cue_scope_stop_starters_and_but_always_stops() -> None:
    clause = "Maybe a blog, I need a gallery, we want a form, but add a menu."
    segs = segment_clause(clause)
    assert len(segs) == 4
    # "gallery" follows stop starter "I"
    g_start = clause.index("gallery")
    assert compute_scope_for_span(clause, g_start, g_start + len("gallery")).hedges == ()
    # "form" follows stop starter "we"
    f_start = clause.index("form")
    assert compute_scope_for_span(clause, f_start, f_start + len("form")).hedges == ()
    # "menu" follows "but"
    m_start = clause.index("menu")
    assert compute_scope_for_span(clause, m_start, m_start + len("menu")).hedges == ()


@pytest.mark.parametrize(
    "starter",
    ["i", "we", "it", "they", "please", "also", "add", "need", "want", "include", "build", "make"],
)
def test_cue_scope_all_spec_stop_starters(starter: str) -> None:
    clause = f"Maybe a blog, {starter} ship gallery"
    idx = clause.index("gallery")
    scope = compute_scope_for_span(clause, idx, idx + len("gallery"))
    assert scope.hedges == ()


def test_cue_scope_standalone_cue_and_clause_wide_prefixes() -> None:
    # Standalone trailing cue applies to whole clause
    c1 = "Build a 5-page site, maybe"
    s1 = compute_scope_for_span(c1, c1.index("5-page site"), c1.index("5-page site") + 11)
    assert "maybe" in s1.hedges

    # Clause-wide leading prefixes affect even segments after stop starters
    for prefix in ("If budget allows", "Unless delayed", "Depending on review", "Once approved"):
        clause = f"{prefix}, we want a shop and please add a blog"
        idx = clause.index("blog")
        scope = compute_scope_for_span(clause, idx, idx + 4)
        assert scope.conditions != ()


def test_cue_scope_quote_spanning_segments_collects_both_cues() -> None:
    clause = "Build a site and maybe a blog"
    start = clause.index("site")
    end = clause.index("blog") + len("blog")
    scope = compute_scope_for_span(clause, start, end)
    assert "maybe" in scope.hedges


def test_cue_scope_second_could_in_polite_request_still_hedged() -> None:
    # First "Could you build" is a polite request; second "could add" is a hedge!
    _, _, items, _ = _eval(
        "Could you build a contact form and could add a blog?",
        [
            {"clause_id": 1, "quote": "contact form", "slot": "features"},
            {"clause_id": 1, "quote": "blog", "slot": "features"},
        ],
    )
    by_q = {it.quote: it for it in items}
    # Whole clause ends in '?' and opens with 'Could you build', so row 4 passes;
    # "contact form" is Confirmed, but "blog" is in a hedged segment ("could add a blog").
    assert by_q["contact form"].status == Status.CONFIRMED
    assert by_q["blog"].status == Status.UNCLEAR


# ---------- Gate rows 1-14 (pass, fail, precedence) ----------


def test_gate_row_1_missing_quote_empty_quote_and_bad_clause_id_discarded() -> None:
    _, _, items, cov = _eval(
        "Build a website.",
        [
            {"clause_id": 1, "quote": "mobile app", "slot": "deliverables"},
            {"clause_id": 1, "quote": "   ", "slot": "deliverables"},
            {"clause_id": 99, "quote": "website", "slot": "deliverables"},
            {"clause_id": "1", "quote": "website", "slot": "deliverables"},
        ],
    )
    assert items == []
    assert cov[1] == ClauseCoverage.NOT_USED


def test_gate_row_2_duplicate_quote_in_clause_unclear() -> None:
    _, _, items, cov = _eval(
        "Add a blog and also plan a blog.",
        [{"clause_id": 1, "quote": "blog", "slot": "features"}],
    )
    assert len(items) == 1
    assert items[0].status == Status.UNCLEAR
    assert "more than once" in (items[0].reason or "")
    assert cov[1] == ClauseCoverage.VAGUE


def test_gate_row_3_quoted_reply_unclear_even_if_otherwise_clean() -> None:
    _, _, items, _ = _eval(
        "> Build a 5-page website.",
        [{"clause_id": 1, "quote": "5-page website", "slot": "deliverables"}],
    )
    assert len(items) == 1
    assert items[0].status == Status.UNCLEAR
    assert "Quoted" in (items[0].reason or "")


@pytest.mark.parametrize(
    "polite",
    [
        "Can you build a contact form?",
        "Could you create a menu page?",
        "Would you design a logo?",
        "Can you please add a gallery?",
        "Could you develop a dashboard?",
        "Would you write copywriting?",
        "Can you set up a booking flow?",
    ],
)
def test_gate_row_4_polite_requests_confirmed(polite: str) -> None:
    quote = polite.rstrip("?").split()[-1]
    if quote == "form":
        quote = "contact form"
    elif quote == "page":
        quote = "menu page"
    elif quote == "flow":
        quote = "booking flow"
    _, _, items, _ = _eval(polite, [{"clause_id": 1, "quote": quote, "slot": "features"}])
    assert len(items) == 1
    assert items[0].status == Status.CONFIRMED


def test_gate_row_4_non_request_question_unclear() -> None:
    _, _, items, _ = _eval(
        "Do we need a blog?",
        [{"clause_id": 1, "quote": "blog", "slot": "features"}],
    )
    assert items[0].status == Status.UNCLEAR
    assert "Question" in (items[0].reason or "")


@pytest.mark.parametrize(
    "phrase",
    [
        "you decide",
        "your choice",
        "up to you",
        "whatever",
        "anything works",
        "as you like",
        "as you think best",
        "don't know",
        "don\u2019t know",
        "no idea",
        "idk",
        "TBD",
        "will tell later",
    ],
)
def test_gate_row_5_non_answers_precede_negation(phrase: str) -> None:
    _, _, items, _ = _eval(
        f"For the layout, {phrase}.",
        [{"clause_id": 1, "quote": "layout", "slot": "design_direction", "polarity": "EXCLUDE"}],
    )
    assert items[0].status == Status.UNCLEAR
    assert items[0].reason == "No decision given"


@pytest.mark.parametrize(
    "hedge",
    [
        "maybe",
        "might",
        "possibly",
        "perhaps",
        "probably",
        "could",
        "if possible",
        "thinking of",
        "not sure",
        "optional",
        "nice to have",
        "later",
        "eventually",
    ],
)
def test_gate_row_5_hedges_unclear(hedge: str) -> None:
    _, _, items, _ = _eval(
        f"Include a booking form, {hedge}.",
        [{"clause_id": 1, "quote": "booking form", "slot": "features"}],
    )
    assert items[0].status == Status.UNCLEAR
    assert "Hedged" in (items[0].reason or "")


@pytest.mark.parametrize(
    "cond_prefix",
    [
        "If budget allows",
        "Unless delayed",
        "Depending on timing",
        "Once approved",
        "As long as free",
    ],
)
def test_gate_row_6_conditions_unclear(cond_prefix: str) -> None:
    _, _, items, _ = _eval(
        f"{cond_prefix}, we want a shop.",
        [{"clause_id": 1, "quote": "shop", "slot": "features"}],
    )
    assert items[0].status == Status.UNCLEAR
    assert "Conditional" in (items[0].reason or "")


def test_gate_row_7_spec_examples_and_exclusion_variants() -> None:
    # 1. "I need a 5-page site and maybe a blog"
    _, _, i1, _ = _eval(
        "I need a 5-page site and maybe a blog.",
        [
            {"clause_id": 1, "quote": "5-page site", "slot": "deliverables"},
            {"clause_id": 1, "quote": "blog", "slot": "features"},
        ],
    )
    m1 = {it.quote: it for it in i1}
    assert m1["5-page site"].status == Status.CONFIRMED
    assert m1["blog"].status == Status.UNCLEAR

    # 2. "Maybe a blog and a shop"
    _, _, i2, _ = _eval(
        "Maybe a blog and a shop.",
        [
            {"clause_id": 1, "quote": "blog", "slot": "features"},
            {"clause_id": 1, "quote": "shop", "slot": "features"},
        ],
    )
    assert all(it.status == Status.UNCLEAR for it in i2)

    # 3. "We don't need a blog or a shop" (curly apostrophe too!)
    _, _, i3, _ = _eval(
        "We don\u2019t need a blog or a shop.",
        [
            {"clause_id": 1, "quote": "blog", "slot": "features", "polarity": "EXCLUDE"},
            {"clause_id": 1, "quote": "shop", "slot": "features", "polarity": "EXCLUDE"},
        ],
    )
    assert all(it.status == Status.CONFIRMED and it.polarity == Polarity.EXCLUDE for it in i3)

    # 4. "No blog, but add a gallery"
    _, _, i4, _ = _eval(
        "No blog, but add a gallery.",
        [
            {"clause_id": 1, "quote": "blog", "slot": "features", "polarity": "EXCLUDE"},
            {"clause_id": 1, "quote": "gallery", "slot": "features", "polarity": "INCLUDE"},
        ],
    )
    m4 = {it.quote: it for it in i4}
    assert (m4["blog"].status, m4["blog"].polarity) == (Status.CONFIRMED, Polarity.EXCLUDE)
    assert (m4["gallery"].status, m4["gallery"].polarity) == (Status.CONFIRMED, Polarity.INCLUDE)

    # 5. Permitted "without", "do not include"
    for text, q in [
        ("Build a website without a newsletter.", "newsletter"),
        ("Do not include the forum.", "forum"),
        ("Don't include payments.", "payments"),
        ("Do not need an app.", "app"),
    ]:
        _, _, res, _ = _eval(
            text, [{"clause_id": 1, "quote": q, "slot": "features", "polarity": "EXCLUDE"}]
        )
        assert res[0].status == Status.CONFIRMED and res[0].polarity == Polarity.EXCLUDE

    # 6. Ambiguous negation ("never", "instead of", "except") -> Unclear even with EXCLUDE
    for text, q in [
        ("Instead of a blog.", "blog"),
        ("Never build a forum.", "forum"),
        ("Exclude everything except gallery.", "gallery"),
    ]:
        _, _, res, _ = _eval(
            text, [{"clause_id": 1, "quote": q, "slot": "features", "polarity": "EXCLUDE"}]
        )
        assert res[0].status == Status.UNCLEAR

    # 7. EXCLUDE claim with NO negation -> Unclear
    _, _, no_neg, _ = _eval(
        "Add a blog.",
        [{"clause_id": 1, "quote": "blog", "slot": "features", "polarity": "EXCLUDE"}],
    )
    assert no_neg[0].status == Status.UNCLEAR

    # 8. INCLUDE claim inside negation -> Unclear
    _, _, conflict_inc, _ = _eval(
        "We don't need a blog.",
        [{"clause_id": 1, "quote": "blog", "slot": "features", "polarity": "INCLUDE"}],
    )
    assert conflict_inc[0].status == Status.UNCLEAR


def test_gate_row_8_reference_and_row_9_attachment() -> None:
    for ref_text, q in [
        ("Match our competitor checkout.", "checkout"),
        ("Similar to the old site header.", "header"),
        ("We used to have a forum.", "forum"),
    ]:
        _, _, items, _ = _eval(ref_text, [{"clause_id": 1, "quote": q, "slot": "features"}])
        assert items[0].status == Status.UNCLEAR
        assert "past or external" in (items[0].reason or "")

    for att_text, q in [
        ("Pricing table — see attached doc.", "Pricing table"),
        ("Specs are in the attached PDF.", "Specs"),
        ("Check the attachment for brand colors.", "brand colors"),
    ]:
        _, _, items, _ = _eval(att_text, [{"clause_id": 1, "quote": q, "slot": "features"}])
        assert items[0].status == Status.UNCLEAR
        assert "attachment" in (items[0].reason or "")


def test_gate_row_10_vague_descriptors_timing_and_quantifiers() -> None:
    _, _, items, _ = _eval(
        "Build a clean booking flow with several filters.",
        [
            {"clause_id": 1, "quote": "clean booking flow", "slot": "features"},
            {"clause_id": 1, "quote": "filters", "slot": "features"},
        ],
    )
    assert all(it.status == Status.UNCLEAR for it in items)

    for qf in ("some", "few", "several", "etc.", "like last time"):
        _, _, res, _ = _eval(
            f"Add {qf} pages.",
            [{"clause_id": 1, "quote": "pages", "slot": "pages"}],
        )
        assert res[0].status == Status.UNCLEAR


@pytest.mark.parametrize(
    "rel", ["next week", "next month", "tomorrow", "end of the month", "in a couple of weeks"]
)
def test_gate_row_11_relative_dates(rel: str) -> None:
    _, _, items, _ = _eval(
        f"Launch by {rel}.",
        [{"clause_id": 1, "quote": rel, "slot": "dates"}],
    )
    assert items[0].status == Status.UNCLEAR
    assert "Relative" in (items[0].reason or "")


def test_gate_row_12_conflicts_mark_both_unclear() -> None:
    # Different page counts
    _, _, i1, _ = _eval(
        "Build a 5-page site. Make it an 8-page site.",
        [
            {"clause_id": 1, "quote": "5-page", "slot": "pages"},
            {"clause_id": 2, "quote": "8-page", "slot": "pages"},
        ],
    )
    assert len(i1) == 2 and all(it.status == Status.UNCLEAR for it in i1)
    assert all("Conflicts" in (it.reason or "") for it in i1)

    # Same page count repeated is NOT a conflict
    _, _, i_same, _ = _eval(
        "Build a 5-page site. Confirm 5 pages total.",
        [
            {"clause_id": 1, "quote": "5-page", "slot": "pages"},
            {"clause_id": 2, "quote": "5 pages", "slot": "pages"},
        ],
    )
    assert all(it.status == Status.CONFIRMED for it in i_same)

    # Different dates
    _, _, i_dt, _ = _eval(
        "Launch by 15 May. Actually 20 June.",
        [
            {"clause_id": 1, "quote": "15 May", "slot": "dates"},
            {"clause_id": 2, "quote": "20 June", "slot": "dates"},
        ],
    )
    assert len(i_dt) == 2 and all(it.status == Status.UNCLEAR for it in i_dt)

    # Opposite polarity on same normalized quote
    _, _, i_pol, _ = _eval(
        "Add a blog. We don't need a blog.",
        [
            {"clause_id": 1, "quote": "blog", "slot": "features", "polarity": "INCLUDE"},
            {"clause_id": 2, "quote": "blog", "slot": "features", "polarity": "EXCLUDE"},
        ],
    )
    assert len(i_pol) == 2 and all(it.status == Status.UNCLEAR for it in i_pol)


def test_gate_row_13_model_flags_and_sanitization() -> None:
    _, _, items, _ = _eval(
        "Add SSO login and dark mode and audit logs.",
        [
            {"clause_id": 1, "quote": "SSO login", "slot": "features", "asserted": False},
            {"clause_id": 1, "quote": "dark mode", "slot": "features", "vague": True},
            {"clause_id": 1, "quote": "audit logs", "slot": "invented_slot", "polarity": "BOGUS"},
            # Duplicate should be deduplicated
            {"clause_id": 1, "quote": "SSO login", "slot": "features", "asserted": True},
        ],
    )
    assert len(items) == 3
    by_q = {it.quote: it for it in items}
    assert by_q["SSO login"].status == Status.UNCLEAR
    assert by_q["dark mode"].status == Status.UNCLEAR
    assert by_q["audit logs"].slot == "other"
    assert by_q["audit logs"].polarity == Polarity.INCLUDE
    assert by_q["audit logs"].status == Status.CONFIRMED


def test_phrase_exceptions_do_not_false_trigger() -> None:
    _, _, items, _ = _eval(
        "Deliver no later than 15 May. Don't forget an optional field for notes.",
        [
            {"clause_id": 1, "quote": "15 May", "slot": "dates"},
            {"clause_id": 2, "quote": "notes", "slot": "features"},
        ],
    )
    assert len(items) == 2
    assert all(it.status == Status.CONFIRMED for it in items)


def test_missed_vague_terms_backfilled_to_right_slots() -> None:
    _, _, items, cov = _eval(
        "Make it modern, user-friendly, and finish ASAP.",
        [],  # model missed everything!
    )
    by_q = {it.quote.lower(): it for it in items}
    assert by_q["modern"].slot == "design_direction"
    assert by_q["modern"].status == Status.UNCLEAR
    assert by_q["user-friendly"].slot == "other"
    assert by_q["user-friendly"].status == Status.UNCLEAR
    assert by_q["asap"].slot == "dates"
    assert by_q["asap"].status == Status.UNCLEAR
    assert cov[1] == ClauseCoverage.VAGUE


def test_non_english_or_non_project_text_confirms_nothing() -> None:
    norm = normalize_text("Bonjour, comment allez-vous aujourd'hui? Merci beaucoup.")
    res = split_clauses(norm)
    claims = extract_rules_claims(res.clauses)
    items, cov = evaluate_claims(res.clauses, claims)
    assert all(it.status != Status.CONFIRMED for it in items)
    assert all(v == ClauseCoverage.NOT_USED for v in cov.values())


def test_spec_canonical_modern_website_quickly() -> None:
    text = "Build a modern website quickly"
    norm = normalize_text(text)
    res = split_clauses(norm)
    items, _ = evaluate_claims(res.clauses, extract_rules_claims(res.clauses))
    by_slot = {(it.slot, it.quote.lower()): it for it in items}
    assert by_slot[("deliverables", "website")].status == Status.CONFIRMED
    assert by_slot[("design_direction", "modern")].status == Status.UNCLEAR
    assert by_slot[("dates", "quickly")].status == Status.UNCLEAR

    assert detect_deliverable_types(norm) == ["website"]
    missing = compute_missing_slots(norm, [it.slot for it in items])
    assert missing[:3] == ["features", "pages", "content_provider"]
    assert "definition_of_done" in missing


def test_rules_fallback_exclusions_dates_budget_and_no_later_than() -> None:
    text = (
        "Build a website with budget $2,500. "
        "We don't need a shop or user logins. "
        "Launch no later than 15 May."
    )
    norm = normalize_text(text)
    res = split_clauses(norm)
    items, _ = evaluate_claims(res.clauses, extract_rules_claims(res.clauses))
    pairs = {(it.polarity, it.slot, it.quote.lower(), it.status) for it in items}
    assert (Polarity.INCLUDE, "deliverables", "website", Status.CONFIRMED) in pairs
    assert (Polarity.INCLUDE, "budget", "$2,500", Status.CONFIRMED) in pairs
    assert (Polarity.EXCLUDE, "features", "shop", Status.CONFIRMED) in pairs
    assert (Polarity.EXCLUDE, "features", "user logins", Status.CONFIRMED) in pairs
    assert (Polarity.INCLUDE, "dates", "15 may", Status.CONFIRMED) in pairs
    assert not any("later than" in q for _, _, q, _ in pairs)


def test_source_label_propagated_from_evaluate_claims() -> None:
    _, _, items, _ = _eval(
        "Add a gallery.",
        [{"clause_id": 1, "quote": "gallery", "slot": "features"}],
        source=ItemSource.PASTED_REPLY,
    )
    assert items[0].source == ItemSource.PASTED_REPLY
