from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from briefready.domain.models import Polarity
from briefready.domain.normalizer import normalize_for_match
from briefready.domain.slots import SINGLE_VALUED_SLOTS

_NUMBER_RE = re.compile(r"\b(\d+)\b")
_ABS_DATE_RE = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*|"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\s+\d{1,2})\b",
    re.IGNORECASE,
)
_WORD_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "and",
        "or",
        "of",
        "to",
        "for",
        "in",
        "on",
        "with",
        "is",
        "be",
        "by",
        "at",
        "we",
        "i",
        "it",
        "that",
        "this",
        "will",
    }
)


class ChangeOutcome(StrEnum):
    REPEAT = "REPEAT"
    CHANGED = "CHANGED"
    REMOVES = "REMOVES"
    NEW = "NEW"
    REVIEW = "REVIEW"


@dataclass(frozen=True, slots=True)
class LockedItemRef:
    id: str
    slot: str
    polarity: Polarity
    quote: str


@dataclass(frozen=True, slots=True)
class ChangeProposal:
    outcome: ChangeOutcome
    locked_item_id: str | None


def _extract_single_value(slot: str, quote: str) -> str | None:
    if slot == "pages":
        m = _NUMBER_RE.search(quote)
        return m.group(1) if m else None
    if slot == "dates":
        m = _ABS_DATE_RE.search(quote)
        return normalize_for_match(m.group(0)) if m else None
    return None


def _content_tokens(text: str) -> set[str]:
    norm = normalize_for_match(text)
    return {tok for tok in _WORD_RE.findall(norm) if tok not in _STOPWORDS}


def extract_locked_items(content: dict[str, object]) -> list[LockedItemRef]:
    """Extract comparable item references from an immutable scope_versions.content snapshot."""
    refs: list[LockedItemRef] = []

    raw_inc = content.get("confirmed_inclusions")
    if isinstance(raw_inc, list):
        for it in raw_inc:
            if isinstance(it, dict) and it.get("id") and it.get("quote"):
                refs.append(
                    LockedItemRef(
                        id=str(it["id"]),
                        slot=str(it.get("slot", "other")),
                        polarity=Polarity.INCLUDE,
                        quote=str(it["quote"]),
                    )
                )

    raw_exc = content.get("confirmed_exclusions")
    if isinstance(raw_exc, list):
        for it in raw_exc:
            if isinstance(it, dict) and it.get("id") and it.get("quote"):
                refs.append(
                    LockedItemRef(
                        id=str(it["id"]),
                        slot=str(it.get("slot", "other")),
                        polarity=Polarity.EXCLUDE,
                        quote=str(it["quote"]),
                    )
                )

    raw_unc = content.get("unclear_items")
    if isinstance(raw_unc, list):
        for it in raw_unc:
            if isinstance(it, dict) and it.get("id") and it.get("quote"):
                pol_str = str(it.get("polarity", "INCLUDE")).upper()
                pol = Polarity.EXCLUDE if pol_str == "EXCLUDE" else Polarity.INCLUDE
                refs.append(
                    LockedItemRef(
                        id=str(it["id"]),
                        slot=str(it.get("slot", "other")),
                        polarity=pol,
                        quote=str(it["quote"]),
                    )
                )
    return refs


def classify_change(
    *,
    slot: str,
    polarity: Polarity,
    quote: str,
    locked_items: Sequence[LockedItemRef],
) -> ChangeProposal:
    """Classify one gated follow-up claim against the latest locked scope version (spec §5)."""
    new_norm = normalize_for_match(quote)

    # 1. REPEAT: same slot, same polarity, same normalized quote
    for ref in locked_items:
        if (
            ref.slot == slot
            and ref.polarity == polarity
            and normalize_for_match(ref.quote) == new_norm
        ):
            return ChangeProposal(outcome=ChangeOutcome.REPEAT, locked_item_id=ref.id)

    # 2. CHANGED: page count or absolute date differs in single-valued slot
    if slot in SINGLE_VALUED_SLOTS and polarity == Polarity.INCLUDE:
        new_val = _extract_single_value(slot, quote)
        if new_val is not None:
            for ref in locked_items:
                if ref.slot == slot and ref.polarity == Polarity.INCLUDE:
                    old_val = _extract_single_value(slot, ref.quote)
                    if old_val is not None and old_val != new_val:
                        return ChangeProposal(outcome=ChangeOutcome.CHANGED, locked_item_id=ref.id)

    # 3. REMOVES: explicit exclusion matching a locked INCLUDE item
    if polarity == Polarity.EXCLUDE:
        for ref in locked_items:
            if ref.polarity == Polarity.INCLUDE and normalize_for_match(ref.quote) == new_norm:
                return ChangeProposal(outcome=ChangeOutcome.REMOVES, locked_item_id=ref.id)

    # 4. NEW: slot had nothing in the locked version
    same_slot = [ref for ref in locked_items if ref.slot == slot]
    if not same_slot:
        return ChangeProposal(outcome=ChangeOutcome.NEW, locked_item_id=None)

    # 5. REVIEW: pre-select locked item with the most shared content words (prefer same slot)
    new_tokens = _content_tokens(quote)
    best_ref = same_slot[0]
    best_score = (-1, -1)  # (shared_words, same_slot_flag)
    for ref in locked_items:
        overlap = len(new_tokens & _content_tokens(ref.quote))
        same_flag = 1 if ref.slot == slot else 0
        score = (overlap, same_flag)
        if score > best_score:
            best_score = score
            best_ref = ref

    return ChangeProposal(outcome=ChangeOutcome.REVIEW, locked_item_id=best_ref.id)
