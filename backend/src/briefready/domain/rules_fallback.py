from __future__ import annotations

import re

from briefready.domain.cue_scope import (
    VAGUE_DESCRIPTORS,
    VAGUE_TIMING_WORDS,
    _mask_exceptions,
    find_phrases,
)
from briefready.domain.models import Clause
from briefready.domain.slots import DELIVERABLE_TYPES

_PAGE_COUNT_RE = re.compile(r"\b(\d+)\s*[-\s]?\s*pages?\b", re.IGNORECASE)
_ABS_DATE_RE = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|(?:\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*)|"
    r"(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\s+\d{1,2}))\b",
    re.IGNORECASE,
)
_EXCLUSION_RE = re.compile(
    r"\b(?:no|without|don't\s+need|do\s+not\s+need|don't\s+include|do\s+not\s+include)"
    r"\s+(?:(?:a|an|the)\s+)?([A-Za-z][A-Za-z0-9\s-]{1,30}?)(?=\s*(?:,|;|\.|and|or|but|$))",
    re.IGNORECASE,
)
_BUDGET_RE = re.compile(r"(?:\$|₹|£|€)\s?\d[\d,]*(?:\.\d+)?|\b\d[\d,]*\s*(?:usd|inr|rs\.?)\b", re.I)


def extract_rules_claims(clauses: list[Clause]) -> list[dict[str, object]]:
    """Deterministic fallback extractor used when the LLM times out or fails."""
    claims: list[dict[str, object]] = []
    all_keywords: list[str] = [kw for keywords, _ in DELIVERABLE_TYPES.values() for kw in keywords]

    for clause in clauses:
        text = clause.text

        # Explicit exclusions (mask exception phrases like "no later than" first!)
        excluded_spans: list[tuple[int, int]] = []
        masked_for_exc = _mask_exceptions(text)
        for m in _EXCLUSION_RE.finditer(masked_for_exc):
            target = text[m.start(1) : m.end(1)].strip()
            if target:
                excluded_spans.append((m.start(1), m.end(1)))
                claims.append(
                    {
                        "clause_id": clause.id,
                        "quote": target,
                        "slot": "features",
                        "polarity": "EXCLUDE",
                        "asserted": True,
                        "vague": False,
                    }
                )
                # Check immediately following "and/or <article?> <phrase>"
                tail_match = re.match(
                    r"\s*(?:and|or)\s+(?:(?:a|an|the)\s+)?"
                    r"([A-Za-z][A-Za-z0-9\s-]{1,30}?)(?=\s*(?:,|;|\.|and|or|but|$))",
                    masked_for_exc[m.end() :],
                    re.IGNORECASE,
                )
                if tail_match:
                    t_start = m.end() + tail_match.start(1)
                    t_end = m.end() + tail_match.end(1)
                    tail_target = text[t_start:t_end].strip()
                    if tail_target:
                        excluded_spans.append((t_start, t_end))
                        claims.append(
                            {
                                "clause_id": clause.id,
                                "quote": tail_target,
                                "slot": "features",
                                "polarity": "EXCLUDE",
                                "asserted": True,
                                "vague": False,
                            }
                        )

        # Deliverable keywords (skip matches already captured as explicit exclusions)
        for kw in all_keywords:
            kw_match = re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", text, re.IGNORECASE)
            if kw_match:
                if any(
                    es <= kw_match.start() and kw_match.end() <= ee for es, ee in excluded_spans
                ):
                    continue
                claims.append(
                    {
                        "clause_id": clause.id,
                        "quote": kw_match.group(0),
                        "slot": "deliverables",
                        "polarity": "INCLUDE",
                        "asserted": True,
                        "vague": False,
                    }
                )

        # Explicit page counts
        for m in _PAGE_COUNT_RE.finditer(text):
            claims.append(
                {
                    "clause_id": clause.id,
                    "quote": m.group(0),
                    "slot": "pages",
                    "polarity": "INCLUDE",
                    "asserted": True,
                    "vague": False,
                }
            )

        # Explicit dates
        for m in _ABS_DATE_RE.finditer(text):
            claims.append(
                {
                    "clause_id": clause.id,
                    "quote": m.group(0),
                    "slot": "dates",
                    "polarity": "INCLUDE",
                    "asserted": True,
                    "vague": False,
                }
            )

        # Budget mentions
        for m in _BUDGET_RE.finditer(text):
            claims.append(
                {
                    "clause_id": clause.id,
                    "quote": m.group(0),
                    "slot": "budget",
                    "polarity": "INCLUDE",
                    "asserted": True,
                    "vague": False,
                }
            )

        # Listed vague descriptors and timing words
        for term in find_phrases(text, VAGUE_DESCRIPTORS + VAGUE_TIMING_WORDS):
            vague_match = re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text, re.IGNORECASE)
            if vague_match:
                slot = (
                    "dates"
                    if term in VAGUE_TIMING_WORDS
                    else (
                        "design_direction"
                        if term in {"modern", "clean", "nice", "attractive", "professional"}
                        else "other"
                    )
                )
                claims.append(
                    {
                        "clause_id": clause.id,
                        "quote": vague_match.group(0),
                        "slot": slot,
                        "polarity": "INCLUDE",
                        "asserted": True,
                        "vague": True,
                    }
                )

    return claims
