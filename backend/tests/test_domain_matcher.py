from __future__ import annotations

from briefready.domain.matcher import (
    ChangeOutcome,
    LockedItemRef,
    classify_change,
    extract_locked_items,
)
from briefready.domain.models import Polarity


def test_extract_locked_items_reads_inclusions_exclusions_and_unclear() -> None:
    content = {
        "confirmed_inclusions": [{"id": "i1", "slot": "pages", "quote": "5-page"}],
        "confirmed_exclusions": [{"id": "e1", "slot": "features", "quote": "blog"}],
        "unclear_items": [{"id": "u1", "slot": "design_direction", "quote": "modern"}],
    }
    refs = extract_locked_items(content)
    assert [(r.id, r.slot, r.polarity, r.quote) for r in refs] == [
        ("i1", "pages", Polarity.INCLUDE, "5-page"),
        ("e1", "features", Polarity.EXCLUDE, "blog"),
        ("u1", "design_direction", Polarity.INCLUDE, "modern"),
    ]


def test_classify_change_repeat_changed_removes_new_and_review() -> None:
    locked = [
        LockedItemRef(id="p1", slot="pages", polarity=Polarity.INCLUDE, quote="5-page"),
        LockedItemRef(id="d1", slot="dates", polarity=Polarity.INCLUDE, quote="15 May"),
        LockedItemRef(id="f1", slot="features", polarity=Polarity.INCLUDE, quote="photo gallery"),
        LockedItemRef(id="f2", slot="features", polarity=Polarity.INCLUDE, quote="contact form"),
    ]

    # REPEAT (case/whitespace normalized)
    rep = classify_change(
        slot="features", polarity=Polarity.INCLUDE, quote="Photo   Gallery", locked_items=locked
    )
    assert rep.outcome == ChangeOutcome.REPEAT and rep.locked_item_id == "f1"

    # CHANGED (pages number differs)
    chg_p = classify_change(
        slot="pages", polarity=Polarity.INCLUDE, quote="8 pages", locked_items=locked
    )
    assert chg_p.outcome == ChangeOutcome.CHANGED and chg_p.locked_item_id == "p1"

    # CHANGED (absolute date differs)
    chg_d = classify_change(
        slot="dates", polarity=Polarity.INCLUDE, quote="20 June", locked_items=locked
    )
    assert chg_d.outcome == ChangeOutcome.CHANGED and chg_d.locked_item_id == "d1"

    # REMOVES (explicit exclusion matching locked INCLUDE item)
    rem = classify_change(
        slot="features", polarity=Polarity.EXCLUDE, quote="photo gallery", locked_items=locked
    )
    assert rem.outcome == ChangeOutcome.REMOVES and rem.locked_item_id == "f1"

    # NEW (slot had nothing in locked version)
    new = classify_change(
        slot="hosting_upkeep", polarity=Polarity.INCLUDE, quote="Vercel", locked_items=locked
    )
    assert new.outcome == ChangeOutcome.NEW and new.locked_item_id is None

    # REVIEW (same slot, shared words pre-select highest overlap item, ignoring stopwords)
    rev = classify_change(
        slot="features",
        polarity=Polarity.INCLUDE,
        quote="a new contact form with CAPTCHA",
        locked_items=locked,
    )
    assert rev.outcome == ChangeOutcome.REVIEW and rev.locked_item_id == "f2"
