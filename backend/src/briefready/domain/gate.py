from __future__ import annotations

import re

from briefready.domain.cue_scope import (
    ATTACHMENT_REF_PHRASES,
    REFERENCE_PHRASES,
    RELATIVE_DATE_PHRASES,
    VAGUE_DESCRIPTORS,
    VAGUE_TIMING_WORDS,
    compute_scope_for_span,
    find_phrases,
)
from briefready.domain.models import Clause, ClauseCoverage, GatedItem, ItemSource, Polarity, Status
from briefready.domain.normalizer import normalize_apostrophes, normalize_for_match
from briefready.domain.slots import SINGLE_VALUED_SLOTS, SLOT_ORDER

RULE_VERSION = "1.0.0"

_POLITE_REQUEST_RE = re.compile(
    r"^\s*(?:can|could|would)\s+you\s+(?:please\s+)?"
    r"(?:build|create|make|design|add|develop|write|set\s+up)\b",
    re.IGNORECASE,
)

# Confirmed exclusion pattern: "no X", "without X", "don't/do not need X", "don't/do not include X"
_DIRECT_EXCLUSION_PREFIX_RE = re.compile(
    r"(?:^|[,;\s])(?:no|without|don't\s+need|do\s+not\s+need|don't\s+include|do\s+not\s+include)"
    r"\s+(?:(?:a|an|the)\s+)?$",
    re.IGNORECASE,
)

_ALLOWED_INHERITED_EXCLUSIONS = frozenset(
    {"no", "without", "don't need", "do not need", "don't include", "do not include"}
)

_NUMBER_RE = re.compile(r"\b(\d+)\b")
_ABS_DATE_RE = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*|"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\s+\d{1,2})\b",
    re.IGNORECASE,
)

_ALL_LISTED_VAGUE: tuple[str, ...] = VAGUE_DESCRIPTORS + VAGUE_TIMING_WORDS
_VALID_SLOTS = frozenset(SLOT_ORDER)


def _find_exact_quote_positions(clause_text: str, quote: str) -> list[int]:
    """Return all start offsets where quote appears as an exact substring."""
    if not quote:
        return []
    positions: list[int] = []
    start = 0
    while True:
        idx = clause_text.find(quote, start)
        if idx == -1:
            break
        positions.append(idx)
        start = idx + 1
    return positions


def _is_valid_confirmed_exclusion(
    clause_text: str, rel_start: int, inherited_negs: tuple[str, ...]
) -> bool:
    """Exclusion is Confirmed only via permitted negation (direct or inherited via and/or)."""
    prefix = normalize_apostrophes(clause_text[:rel_start])
    if _DIRECT_EXCLUSION_PREFIX_RE.search(prefix):
        return True
    if inherited_negs:
        # Must be inherited through 'and' or 'or' from a permitted negation cue
        norm_inherited = {normalize_apostrophes(n).lower() for n in inherited_negs}
        if norm_inherited and norm_inherited.issubset(_ALLOWED_INHERITED_EXCLUSIONS):
            return True
    return False


def _extract_slot_value(slot: str, quote: str) -> str | None:
    if slot == "pages":
        m = _NUMBER_RE.search(quote)
        return m.group(1) if m else None
    if slot == "dates":
        m = _ABS_DATE_RE.search(quote)
        return normalize_for_match(m.group(0)) if m else None
    return None


def _is_question_non_request(clause_text: str) -> bool:
    return clause_text.rstrip().endswith("?") and not _POLITE_REQUEST_RE.match(clause_text)


def _gate_single_claim(
    clause: Clause,
    quote: str,
    slot: str,
    polarity: Polarity,
    asserted: bool,
    vague: bool,
    source: ItemSource,
) -> GatedItem | None:
    """Apply gate rows 1..11, 13, 14 to a single claim. Returns None if discarded (row 1)."""
    clean_slot = slot if slot in _VALID_SLOTS else "other"

    # Row 1: Quote not in clause -> Discard
    positions = _find_exact_quote_positions(clause.text, quote)
    if not positions:
        return None

    rel_start = positions[0]
    rel_end = rel_start + len(quote)
    abs_start = clause.start + rel_start
    abs_end = clause.start + rel_end

    # Row 2: Quote occurs twice in clause -> Unclear
    if len(positions) > 1:
        return GatedItem(
            clause_id=clause.id,
            slot=clean_slot,
            polarity=polarity,
            quote=quote,
            start=abs_start,
            end=abs_end,
            status=Status.UNCLEAR,
            reason="Quote appears more than once in this clause",
            source=source,
        )

    # Row 3: Quoted-reply line (>) -> Unclear
    if clause.is_quoted_reply:
        return GatedItem(
            clause_id=clause.id,
            slot=clean_slot,
            polarity=polarity,
            quote=quote,
            start=abs_start,
            end=abs_end,
            status=Status.UNCLEAR,
            reason="Quoted reply line",
            source=source,
        )

    # Row 4: Question that is not a polite request -> Unclear
    if _is_question_non_request(clause.text):
        return GatedItem(
            clause_id=clause.id,
            slot=clean_slot,
            polarity=polarity,
            quote=quote,
            start=abs_start,
            end=abs_end,
            status=Status.UNCLEAR,
            reason="Question, not a confirmed request",
            source=source,
        )

    scope = compute_scope_for_span(clause.text, rel_start, rel_end)

    # Row 5: Non-answer or hedge in scope -> Unclear (non-answers checked BEFORE negation)
    if scope.non_answers:
        return GatedItem(
            clause_id=clause.id,
            slot=clean_slot,
            polarity=polarity,
            quote=quote,
            start=abs_start,
            end=abs_end,
            status=Status.UNCLEAR,
            reason="No decision given",
            source=source,
        )
    if scope.hedges:
        return GatedItem(
            clause_id=clause.id,
            slot=clean_slot,
            polarity=polarity,
            quote=quote,
            start=abs_start,
            end=abs_end,
            status=Status.UNCLEAR,
            reason=f'Hedged language: "{scope.hedges[0]}"',
            source=source,
        )

    # Row 6: Condition in scope -> Unclear
    if scope.conditions:
        return GatedItem(
            clause_id=clause.id,
            slot=clean_slot,
            polarity=polarity,
            quote=quote,
            start=abs_start,
            end=abs_end,
            status=Status.UNCLEAR,
            reason=f'Conditional language: "{scope.conditions[0]}"',
            source=source,
        )

    # Row 7: Negation conflicts with polarity or is ambiguous -> Unclear
    if polarity == Polarity.EXCLUDE:
        if not scope.negations or not _is_valid_confirmed_exclusion(
            clause.text, rel_start, scope.inherited_negation_phrases
        ):
            return GatedItem(
                clause_id=clause.id,
                slot=clean_slot,
                polarity=polarity,
                quote=quote,
                start=abs_start,
                end=abs_end,
                status=Status.UNCLEAR,
                reason="Ambiguous negation for exclusion",
                source=source,
            )
    elif scope.negations:
        return GatedItem(
            clause_id=clause.id,
            slot=clean_slot,
            polarity=polarity,
            quote=quote,
            start=abs_start,
            end=abs_end,
            status=Status.UNCLEAR,
            reason=f'Negation conflicts with inclusion: "{scope.negations[0]}"',
            source=source,
        )

    # Row 8: competitor, old site, used to -> Unclear
    refs = find_phrases(clause.text, REFERENCE_PHRASES)
    if refs:
        return GatedItem(
            clause_id=clause.id,
            slot=clean_slot,
            polarity=polarity,
            quote=quote,
            start=abs_start,
            end=abs_end,
            status=Status.UNCLEAR,
            reason=f'References past or external work: "{refs[0]}"',
            source=source,
        )

    # Row 9: Detail is in an attachment -> Unclear
    attach_refs = find_phrases(clause.text, ATTACHMENT_REF_PHRASES)
    if attach_refs:
        return GatedItem(
            clause_id=clause.id,
            slot=clean_slot,
            polarity=polarity,
            quote=quote,
            start=abs_start,
            end=abs_end,
            status=Status.UNCLEAR,
            reason="Detail is in an attachment (not reviewed)",
            source=source,
        )

    # Row 10: Vague descriptor/timing word in quote, or vague quantifier in scope -> Unclear
    quote_vague = find_phrases(quote, _ALL_LISTED_VAGUE)
    if quote_vague:
        return GatedItem(
            clause_id=clause.id,
            slot=clean_slot,
            polarity=polarity,
            quote=quote,
            start=abs_start,
            end=abs_end,
            status=Status.UNCLEAR,
            reason=f'Vague term: "{quote_vague[0]}"',
            source=source,
        )
    if scope.quantifiers:
        return GatedItem(
            clause_id=clause.id,
            slot=clean_slot,
            polarity=polarity,
            quote=quote,
            start=abs_start,
            end=abs_end,
            status=Status.UNCLEAR,
            reason=f'Vague quantifier: "{scope.quantifiers[0]}"',
            source=source,
        )

    # Row 11: Relative date -> Unclear
    rel_dates = find_phrases(quote, RELATIVE_DATE_PHRASES)
    if rel_dates:
        return GatedItem(
            clause_id=clause.id,
            slot=clean_slot,
            polarity=polarity,
            quote=quote,
            start=abs_start,
            end=abs_end,
            status=Status.UNCLEAR,
            reason=f'Relative or unspecific date: "{rel_dates[0]}"',
            source=source,
        )

    # Row 13: asserted=false or vague=true -> Unclear (can only lower status)
    if not asserted or vague:
        return GatedItem(
            clause_id=clause.id,
            slot=clean_slot,
            polarity=polarity,
            quote=quote,
            start=abs_start,
            end=abs_end,
            status=Status.UNCLEAR,
            reason="Flagged as non-asserted or vague",
            source=source,
        )

    # Row 14: Confirmed
    return GatedItem(
        clause_id=clause.id,
        slot=clean_slot,
        polarity=polarity,
        quote=quote,
        start=abs_start,
        end=abs_end,
        status=Status.CONFIRMED,
        reason=None,
        source=source,
    )


def _apply_conflict_check(items: list[GatedItem]) -> list[GatedItem]:
    """Row 12: Conflicts with another client claim -> mark BOTH Unclear."""
    conflict_indices: set[int] = set()
    # 1. Opposite polarity on same normalized quote
    by_norm_quote: dict[str, list[tuple[int, Polarity]]] = {}
    for idx, item in enumerate(items):
        key = normalize_for_match(item.quote)
        by_norm_quote.setdefault(key, []).append((idx, item.polarity))
    for entries in by_norm_quote.values():
        polarities = {p for _, p in entries}
        if len(polarities) > 1:
            for idx, _ in entries:
                conflict_indices.add(idx)

    # 2. Different values in single-valued slots (pages, dates)
    by_slot_val: dict[str, list[tuple[int, str]]] = {}
    for idx, item in enumerate(items):
        if item.slot in SINGLE_VALUED_SLOTS and item.polarity == Polarity.INCLUDE:
            val = _extract_slot_value(item.slot, item.quote)
            if val is not None:
                by_slot_val.setdefault(item.slot, []).append((idx, val))
    for entries_sv in by_slot_val.values():
        values = {v for _, v in entries_sv}
        if len(values) > 1:
            for idx, _ in entries_sv:
                conflict_indices.add(idx)

    if not conflict_indices:
        return items

    result: list[GatedItem] = []
    for idx, item in enumerate(items):
        if idx in conflict_indices:
            result.append(
                GatedItem(
                    clause_id=item.clause_id,
                    slot=item.slot,
                    polarity=item.polarity,
                    quote=item.quote,
                    start=item.start,
                    end=item.end,
                    status=Status.UNCLEAR,
                    reason="Conflicts with another client statement",
                    source=item.source,
                )
            )
        else:
            result.append(item)
    return result


def _slot_for_missed_term(term: str) -> str:
    low = term.lower()
    if low in VAGUE_TIMING_WORDS:
        return "dates"
    if low in {"modern", "clean", "nice", "attractive", "professional"}:
        return "design_direction"
    return "other"


def _add_missed_vague_terms(
    clauses: list[Clause],
    items: list[GatedItem],
    source: ItemSource,
) -> list[GatedItem]:
    """Ensure any listed vague term the model missed still creates an Unclear point."""
    extra: list[GatedItem] = []
    covered_ranges: dict[int, list[tuple[int, int]]] = {}
    for it in items:
        covered_ranges.setdefault(it.clause_id, []).append((it.start, it.end))

    for clause in clauses:
        hits = find_phrases(clause.text, _ALL_LISTED_VAGUE)
        for term in hits:
            m = re.search(rf"(?<!\w){re.escape(term)}(?!\w)", clause.text, re.IGNORECASE)
            if not m:
                continue
            abs_start = clause.start + m.start()
            abs_end = clause.start + m.end()
            # Skip if an existing item already covers this exact span
            ranges = covered_ranges.get(clause.id, [])
            if any(s <= abs_start and e >= abs_end for s, e in ranges):
                continue
            extra.append(
                GatedItem(
                    clause_id=clause.id,
                    slot=_slot_for_missed_term(term),
                    polarity=Polarity.INCLUDE,
                    quote=clause.text[m.start() : m.end()],
                    start=abs_start,
                    end=abs_end,
                    status=Status.UNCLEAR,
                    reason=f'Vague term: "{term}"',
                    source=source,
                )
            )
            covered_ranges.setdefault(clause.id, []).append((abs_start, abs_end))

    return [*items, *extra]


def evaluate_claims(
    clauses: list[Clause],
    proposed_claims: list[dict[str, object]],
    *,
    source: ItemSource = ItemSource.CLIENT_MESSAGE,
) -> tuple[list[GatedItem], dict[int, ClauseCoverage]]:
    """Run proposed claims through the deterministic 14-row evidence gate."""
    clause_map = {c.id: c for c in clauses}
    gated: list[GatedItem] = []
    seen_keys: set[tuple[int, str, str, str]] = set()

    for raw in proposed_claims:
        cid = raw.get("clause_id")
        quote = raw.get("quote")
        slot = raw.get("slot")
        pol_raw = raw.get("polarity", "INCLUDE")
        asserted_raw = raw.get("asserted", True)
        vague_raw = raw.get("vague", False)

        if not isinstance(cid, int) or cid not in clause_map:
            continue
        if not isinstance(quote, str) or not quote.strip():
            continue
        if not isinstance(slot, str):
            slot = "other"

        try:
            polarity = Polarity(str(pol_raw).upper())
        except ValueError:
            polarity = Polarity.INCLUDE

        asserted = bool(asserted_raw) if isinstance(asserted_raw, bool) else True
        vague = bool(vague_raw) if isinstance(vague_raw, bool) else False

        dedup_key = (cid, normalize_for_match(quote), slot, polarity.value)
        if dedup_key in seen_keys:
            continue

        item = _gate_single_claim(
            clause=clause_map[cid],
            quote=quote,
            slot=slot,
            polarity=polarity,
            asserted=asserted,
            vague=vague,
            source=source,
        )
        if item is not None:
            gated.append(item)
            seen_keys.add(dedup_key)

    gated = _add_missed_vague_terms(clauses, gated, source)
    gated = _apply_conflict_check(gated)
    gated.sort(key=lambda it: (it.clause_id, it.start, it.end))

    coverage: dict[int, ClauseCoverage] = {}
    for clause in clauses:
        clause_items = [it for it in gated if it.clause_id == clause.id]
        if not clause_items:
            coverage[clause.id] = ClauseCoverage.NOT_USED
        elif any(it.status == Status.CONFIRMED for it in clause_items):
            coverage[clause.id] = ClauseCoverage.USED
        else:
            coverage[clause.id] = ClauseCoverage.VAGUE

    return gated, coverage
