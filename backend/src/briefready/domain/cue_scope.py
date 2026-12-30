from __future__ import annotations

import re
from dataclasses import dataclass

from briefready.domain.normalizer import normalize_apostrophes

# Segments split on commas and coordinating conjunctions ("and", "or", "but")
_SEGMENT_SPLIT_RE = re.compile(r"(,|\b(?:and|or|but)\b)", re.IGNORECASE)

# Following segment starters that STOP cue propagation
_STOP_STARTERS = frozenset(
    {
        "i",
        "we",
        "it",
        "they",
        "please",
        "also",
        "add",
        "need",
        "want",
        "include",
        "build",
        "make",
    }
)

# Clause-level leading conditions apply to the whole clause
_CLAUSE_WIDE_PREFIX_RE = re.compile(
    r"^\s*(?:if|unless|depending|once|as\s+long\s+as|provided\s+that|assuming)\b",
    re.IGNORECASE,
)

# Exceptions that must NOT trigger cue rules
EXCEPTION_PHRASES: tuple[str, ...] = (
    "no later than",
    "don't forget",
    "do not forget",
    "optional field",
    "optional fields",
)

NON_ANSWER_PHRASES: tuple[str, ...] = (
    "you decide",
    "your choice",
    "up to you",
    "whatever",
    "anything works",
    "as you like",
    "as you think best",
    "don't know",
    "do not know",
    "no idea",
    "idk",
    "tbd",
    "will tell later",
)

HEDGE_PHRASES: tuple[str, ...] = (
    "if possible",
    "thinking of",
    "not sure",
    "nice to have",
    "maybe",
    "might",
    "possibly",
    "perhaps",
    "probably",
    "could",
    "optional",
    "later",
    "eventually",
)

CONDITION_PHRASES: tuple[str, ...] = (
    "if budget allows",
    "depending on",
    "as long as",
    "provided that",
    "if we have",
    "if time allows",
    "if",
    "unless",
    "depending",
    "once",
    "assuming",
)

NEGATION_PHRASES: tuple[str, ...] = (
    "don't include",
    "do not include",
    "don't need",
    "do not need",
    "instead of",
    "no need",
    "without",
    "don't",
    "do not",
    "never",
    "except",
    "not",
    "no",
)

VAGUE_QUANTIFIER_PHRASES: tuple[str, ...] = (
    "like last time",
    "some",
    "few",
    "several",
    "etc.",
    "etc",
)

VAGUE_DESCRIPTORS: tuple[str, ...] = (
    "user-friendly",
    "user friendly",
    "professional",
    "attractive",
    "modern",
    "simple",
    "clean",
    "nice",
    "basic",
)

VAGUE_TIMING_WORDS: tuple[str, ...] = (
    "quickly",
    "quick",
    "asap",
    "soon",
)

RELATIVE_DATE_PHRASES: tuple[str, ...] = (
    "in a couple of weeks",
    "in a couple weeks",
    "in a few days",
    "in a few weeks",
    "end of the month",
    "end of month",
    "end of the week",
    "end of week",
    "next month",
    "next week",
    "this month",
    "this week",
    "tomorrow",
    "later",
    "soon",
    "asap",
)

REFERENCE_PHRASES: tuple[str, ...] = (
    "competitor",
    "old site",
    "used to",
)

ATTACHMENT_REF_PHRASES: tuple[str, ...] = (
    "see attached",
    "attached file",
    "attached doc",
    "attached pdf",
    "in the attachment",
    "in the attached",
    "see the attachment",
    "the attachment",
    "an attachment",
    "attached",
)


def _phrase_pattern(phrase: str) -> re.Pattern[str]:
    norm = normalize_apostrophes(phrase).lower()
    escaped = re.escape(norm)
    start_b = r"(?<!\w)" if norm[0].isalnum() else ""
    end_b = r"(?!\w)" if norm[-1].isalnum() else ""
    return re.compile(f"{start_b}{escaped}{end_b}", re.IGNORECASE)


def _mask_exceptions(text: str) -> str:
    """Replace exception phrases with spaces of equal length to preserve indices."""
    masked = normalize_apostrophes(text)
    for phrase in EXCEPTION_PHRASES:
        pat = _phrase_pattern(phrase)
        masked = pat.sub(lambda m: " " * len(m.group(0)), masked)
    return masked


def find_phrases(
    text: str, phrases: tuple[str, ...], *, apply_exceptions: bool = True
) -> list[str]:
    """Find matching listed phrases on word boundaries, case/apostrophe insensitive."""
    haystack = _mask_exceptions(text) if apply_exceptions else normalize_apostrophes(text)
    found: list[str] = []
    for phrase in phrases:
        if _phrase_pattern(phrase).search(haystack):
            # Skip substrings of already matched longer phrases (e.g. "do not" vs "do not need")
            p_low = phrase.lower()
            if not any(
                p_low in existing.lower() and p_low != existing.lower() for existing in found
            ):
                found.append(phrase)
    return found


@dataclass(frozen=True, slots=True)
class Segment:
    index: int
    start: int
    end: int
    text: str
    connector_before: str  # "", ",", "and", "or", "but"
    local_non_answers: tuple[str, ...]
    local_hedges: tuple[str, ...]
    local_conditions: tuple[str, ...]
    local_negations: tuple[str, ...]
    local_quantifiers: tuple[str, ...]
    is_standalone_cue: bool


@dataclass(frozen=True, slots=True)
class SegmentScope:
    non_answers: tuple[str, ...]
    hedges: tuple[str, ...]
    conditions: tuple[str, ...]
    negations: tuple[str, ...]
    quantifiers: tuple[str, ...]
    inherited_negation_phrases: tuple[str, ...]


def segment_clause(clause_text: str) -> list[Segment]:
    """Split a clause into segments at commas, 'and', 'or', 'but' with exact offsets."""
    segments: list[Segment] = []
    pos = 0
    connector = ""
    for match in _SEGMENT_SPLIT_RE.finditer(clause_text):
        seg_text = clause_text[pos : match.start()]
        stripped = seg_text.strip()
        if stripped:
            s = pos + len(seg_text) - len(seg_text.lstrip())
            e = pos + len(seg_text.rstrip())
            segments.append(_build_segment(len(segments), s, e, clause_text[s:e], connector))
        connector = match.group(1).lower()
        pos = match.end()

    tail = clause_text[pos:]
    if tail.strip():
        s = pos + len(tail) - len(tail.lstrip())
        e = pos + len(tail.rstrip())
        segments.append(_build_segment(len(segments), s, e, clause_text[s:e], connector))

    if not segments and clause_text.strip():
        segments.append(_build_segment(0, 0, len(clause_text), clause_text, ""))
    return segments


def _build_segment(idx: int, start: int, end: int, text: str, connector_before: str) -> Segment:
    non_answers = tuple(find_phrases(text, NON_ANSWER_PHRASES))
    hedges = tuple(find_phrases(text, HEDGE_PHRASES))
    conditions = tuple(find_phrases(text, CONDITION_PHRASES))
    negations = tuple(find_phrases(text, NEGATION_PHRASES))
    quantifiers = tuple(find_phrases(text, VAGUE_QUANTIFIER_PHRASES))
    words = re.findall(r"[A-Za-z0-9']+", normalize_apostrophes(text))
    # Standalone cue like ", maybe" or ", probably" (or ", don't know")
    cue_tokens = set()
    for grp in (hedges, conditions, non_answers):
        for p in grp:
            cue_tokens.update(re.findall(r"[A-Za-z0-9']+", p.lower()))
    is_standalone = bool(words) and all(w.lower() in cue_tokens for w in words) and bool(cue_tokens)
    return Segment(
        index=idx,
        start=start,
        end=end,
        text=text,
        connector_before=connector_before,
        local_non_answers=non_answers,
        local_hedges=hedges,
        local_conditions=conditions,
        local_negations=negations,
        local_quantifiers=quantifiers,
        is_standalone_cue=is_standalone,
    )


def _segment_stops_propagation(seg: Segment) -> bool:
    if seg.connector_before == "but":
        return True
    first_word_match = re.match(r"^\s*([A-Za-z']+)", seg.text)
    if not first_word_match:
        return False
    return normalize_apostrophes(first_word_match.group(1)).lower() in _STOP_STARTERS


def _is_polite_request_could(seg: Segment, hedge: str) -> bool:
    """Ignore 'could' ONLY when it opens a polite request in segment 0 ('Could you build...')."""
    if hedge != "could" or seg.index != 0:
        return False
    return bool(
        re.match(
            r"^\s*could\s+you\s+(?:please\s+)?(?:build|create|make|design|add|develop|write|set\s+up)\b",
            seg.text,
            re.IGNORECASE,
        )
    )


def compute_scope_for_span(clause_text: str, rel_start: int, rel_end: int) -> SegmentScope:
    """Determine cues in scope for quote span [rel_start, rel_end) within clause_text."""
    segments = segment_clause(clause_text)
    if not segments:
        return SegmentScope((), (), (), (), (), ())

    # Segments overlapping the quote span
    overlapping = [s for s in segments if s.start < rel_end and s.end > rel_start]
    if not overlapping:
        overlapping = [segments[0]]

    clause_wide = bool(_CLAUSE_WIDE_PREFIX_RE.match(clause_text))
    standalone_cues = [s for s in segments if s.is_standalone_cue]

    non_answers: list[str] = []
    hedges: list[str] = []
    conditions: list[str] = []
    negations: list[str] = []
    quantifiers: list[str] = []
    inherited_negations: list[str] = []

    def _add_unique(target: list[str], values: tuple[str, ...]) -> None:
        for v in values:
            if v not in target:
                target.append(v)

    # 1. Clause-wide condition prefix applies to whole clause
    if clause_wide:
        first_cond = find_phrases(segments[0].text, CONDITION_PHRASES)
        _add_unique(conditions, tuple(first_cond) or ("if",))

    # 2. Standalone cues (e.g. "..., maybe") affect the whole clause
    for sc in standalone_cues:
        _add_unique(non_answers, sc.local_non_answers)
        _add_unique(
            hedges,
            tuple(h for h in sc.local_hedges if not _is_polite_request_could(sc, h)),
        )
        _add_unique(conditions, sc.local_conditions)

    # 3. For each overlapping segment, collect its own cues + propagated preceding cues
    for target in overlapping:
        # Walk forward from index 0 maintaining active propagated cues
        active_na: list[str] = []
        active_h: list[str] = []
        active_c: list[str] = []
        active_n: list[str] = []
        active_q: list[str] = []

        for seg in segments[: target.index + 1]:
            if _segment_stops_propagation(seg):
                active_na.clear()
                active_h.clear()
                active_c.clear()
                active_n.clear()
                active_q.clear()

            if seg.index < target.index:
                if seg.local_non_answers:
                    _add_unique(active_na, seg.local_non_answers)
                filtered_h = tuple(
                    h for h in seg.local_hedges if not _is_polite_request_could(seg, h)
                )
                if filtered_h:
                    _add_unique(active_h, filtered_h)
                if seg.local_conditions:
                    _add_unique(active_c, seg.local_conditions)
                if seg.local_negations:
                    _add_unique(active_n, seg.local_negations)
                if seg.local_quantifiers:
                    _add_unique(active_q, seg.local_quantifiers)
            else:
                _add_unique(non_answers, tuple(active_na))
                _add_unique(non_answers, seg.local_non_answers)
                _add_unique(hedges, tuple(active_h))
                _add_unique(
                    hedges,
                    tuple(h for h in seg.local_hedges if not _is_polite_request_could(seg, h)),
                )
                _add_unique(conditions, tuple(active_c))
                _add_unique(conditions, seg.local_conditions)
                _add_unique(negations, seg.local_negations)
                _add_unique(negations, tuple(active_n))
                _add_unique(inherited_negations, tuple(active_n))
                _add_unique(quantifiers, tuple(active_q))
                _add_unique(quantifiers, seg.local_quantifiers)

    return SegmentScope(
        non_answers=tuple(non_answers),
        hedges=tuple(hedges),
        conditions=tuple(conditions),
        negations=tuple(negations),
        quantifiers=tuple(quantifiers),
        inherited_negation_phrases=tuple(inherited_negations),
    )
