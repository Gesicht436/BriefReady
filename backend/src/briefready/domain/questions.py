from __future__ import annotations

import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from briefready.domain.cue_scope import VAGUE_DESCRIPTORS, VAGUE_TIMING_WORDS, find_phrases
from briefready.domain.gate import evaluate_claims
from briefready.domain.models import Clause, GatedItem, ItemSource, Polarity, Status
from briefready.domain.normalizer import normalize_for_match, normalize_text
from briefready.domain.slots import SINGLE_VALUED_SLOTS, SLOT_ORDER
from briefready.domain.splitter import split_clauses

DRAFT_SLOT_ORDER: tuple[str, ...] = SLOT_ORDER

_PRICE_PATTERN = re.compile(
    r"(?:(?:[$₹£€]|usd|inr|rs\.?|eur|gbp)\s?\d[\d,]*(?:\.\d+)?|"
    r"\b\d[\d,]*(?:\.\d+)?\s*(?:usd|inr|rs\.?|eur|gbp)\b)",
    re.IGNORECASE,
)
_RANGE_PATTERN = re.compile(r"\b\d+\s*(?:-|\u2013|to)\s*\d+\b", re.IGNORECASE)
_EITHER_OR_PATTERN = re.compile(r"\b(?:either\b|\bor\b)", re.IGNORECASE)
_BARE_NON_DECISION_RE = re.compile(r"^\s*(?:no|none|n/a|na|nope|nothing)\s*[.!]?\s*$", re.I)
_TYPED_EXCLUSION_RE = re.compile(
    r"^\s*(?:no|without|don't\s+need|do\s+not\s+need|don't\s+include|do\s+not\s+include)"
    r"\s+(?:(?:a|an|the)\s+)?(.+?)\s*$",
    re.IGNORECASE,
)
_ALL_VAGUE = VAGUE_DESCRIPTORS + VAGUE_TIMING_WORDS


@dataclass(frozen=True, slots=True)
class DraftedOption:
    id: str
    label: str
    concrete: bool
    visual_key: str | None = None


@dataclass(frozen=True, slots=True)
class DraftedQuestion:
    slot: str
    body: str
    rank: int
    options: list[DraftedOption]


def strip_prices(label: str) -> str:
    """Remove any accidental currency/price snippets from option labels."""
    cleaned = _PRICE_PATTERN.sub("", label)
    cleaned = re.sub(r"\(\s*\)", "", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip(" ,;-\u2013\u2014")


_OPEN_MARKERS_RE = re.compile(
    r"\b(?:maybe|approx|approximately|flexible|tbd|not\s+sure|depends|roughly|similar|"
    r"another\s+date|(?:about|around)\s+(?:\d+|a|an|one|two|three|four|five|six|seven|eight|"
    r"nine|ten|half|most))\b",
    re.IGNORECASE,
)


def is_option_concrete(label: str) -> bool:
    """Return False for ranges, either/or phrasing, or vague descriptor/timing words."""
    clean = label.strip()
    if not clean:
        return False
    if _RANGE_PATTERN.search(clean):
        return False
    if _EITHER_OR_PATTERN.search(clean):
        return False
    if find_phrases(clean, _ALL_VAGUE):
        return False
    low = normalize_for_match(clean)
    return not _OPEN_MARKERS_RE.search(low)


def sanitize_options(raw_options: list[dict[str, object]]) -> list[DraftedOption]:
    """Deduplicate, strip prices, cap at 4 (min 2 handled by caller), compute concrete flag."""
    seen: set[str] = set()
    out: list[DraftedOption] = []
    for raw in raw_options:
        label_raw = normalize_text(str(raw.get("label", ""))).strip()
        cleaned = strip_prices(label_raw)[:140]
        if not cleaned:
            continue
        norm = normalize_for_match(cleaned)
        if norm in seen:
            continue
        # Reserved choices are always appended by the UI — never duplicate them in options
        if norm in {"something else", "not sure"}:
            continue
        seen.add(norm)
        raw_visual = raw.get("visual_key")
        visual_key = str(raw_visual) if isinstance(raw_visual, str) and raw_visual else None
        out.append(
            DraftedOption(
                id=str(raw.get("id") or f"opt-{uuid.uuid4().hex[:8]}"),
                label=cleaned,
                concrete=is_option_concrete(cleaned),
                visual_key=visual_key,
            )
        )
        if len(out) >= 4:
            break
    return out


def unresolved_slots_in_order(
    missing_slots: Sequence[str],
    unclear_slots: Sequence[str],
    confirmed_slots: Sequence[str] = (),
) -> list[str]:
    """Return unique unresolved slots (Missing & Unclear ranked equally) in spec §5 order."""
    # Any slot with an Unclear item stays unresolved even if another item in it is Confirmed
    candidates = set(missing_slots) | set(unclear_slots)
    _ = confirmed_slots
    return [slot for slot in DRAFT_SLOT_ORDER if slot in candidates]


def static_question_for_slot(
    slot: str,
    *,
    rank: int,
    client_quote: str | None = None,
) -> DraftedQuestion:
    """Deterministic fallback question + 2 to 4 distinct options keyed by slot."""
    quoted = f' (you mentioned "{client_quote}")' if client_quote else ""
    library: dict[str, tuple[str, list[dict[str, object]]]] = {
        "deliverables": (
            f"Which primary deliverable should this project produce{quoted}?",
            [
                {"label": "Marketing website", "visual_key": "web"},
                {"label": "Web app or dashboard", "visual_key": "app"},
                {"label": "Brand identity kit", "visual_key": "brand"},
                {"label": "Written copy package", "visual_key": "copy"},
            ],
        ),
        "features": (
            f"Which core features must be included in v1{quoted}?",
            [
                {"label": "Contact form only", "visual_key": "form"},
                {"label": "Photo gallery and contact form", "visual_key": "gallery"},
                {"label": "Booking or scheduling flow", "visual_key": "calendar"},
                {"label": "Searchable catalogue", "visual_key": "grid"},
            ],
        ),
        "pages": (
            f"How many pages should the website include{quoted}?",
            [
                {"label": "1 landing page", "visual_key": "pages_1"},
                {"label": "3 pages", "visual_key": "pages_3"},
                {"label": "5 pages", "visual_key": "pages_5"},
                {"label": "About 8 to 10 pages", "visual_key": "pages_many"},
            ],
        ),
        "content_provider": (
            "Who will provide the final text, photos, and brand assets?",
            [
                {"label": "Client provides all text and images", "visual_key": "user"},
                {"label": "Freelancer writes text; client sends photos", "visual_key": "split"},
                {"label": "Freelancer creates both text and stock visuals", "visual_key": "pen"},
            ],
        ),
        "dates": (
            f"What target delivery date should we aim for{quoted}?",
            [
                {"label": "Within 1 week", "visual_key": "cal_fast"},
                {"label": "Within 2 weeks", "visual_key": "cal_2w"},
                {"label": "Within 1 month", "visual_key": "cal_1m"},
                {"label": "Flexible / another date", "visual_key": "cal_flex"},
            ],
        ),
        "definition_of_done": (
            "What makes this project ready to sign off as complete?",
            [
                {"label": "Live on your domain and tested on mobile", "visual_key": "rocket"},
                {"label": "Delivered as final source files", "visual_key": "files"},
                {"label": "Approved staging preview link", "visual_key": "check"},
            ],
        ),
        "goal": (
            "What is the main outcome you want from this project?",
            [
                {"label": "Collect enquiries or leads", "visual_key": "target"},
                {"label": "Showcase menu, work, or portfolio", "visual_key": "gallery"},
                {"label": "Streamline internal team tasks", "visual_key": "app"},
            ],
        ),
        "constraints": (
            "Are there any technical or accessibility constraints we must follow?",
            [
                {"label": "Mobile-first responsive layout", "visual_key": "mobile"},
                {"label": "Must integrate with existing site", "visual_key": "link"},
                {"label": "No special constraints known", "visual_key": "check"},
            ],
        ),
        "responsibilities": (
            "Who handles final review, approvals, and feedback?",
            [
                {"label": "Single point of contact", "visual_key": "user"},
                {"label": "Two-person review team", "visual_key": "split"},
                {"label": "Stakeholder committee", "visual_key": "grid"},
            ],
        ),
        "design_direction": (
            f"Which visual style feels closest to what you want{quoted}?",
            [
                {"label": "Clean and minimal", "visual_key": "style_minimal"},
                {"label": "Bold and vivid", "visual_key": "style_bold"},
                {"label": "Warm editorial", "visual_key": "style_editorial"},
                {"label": "Dark technical", "visual_key": "style_dark"},
            ],
        ),
        "hosting_upkeep": (
            "Who will handle hosting, domain setup, and updates after launch?",
            [
                {"label": "Client manages hosting and domain", "visual_key": "user"},
                {"label": "Freelancer sets up; client takes over", "visual_key": "split"},
                {"label": "Ongoing maintenance requested", "visual_key": "wrench"},
            ],
        ),
        "budget": (
            f"Have you set a working scope boundary for this project{quoted}?",
            [
                {"label": "Small starter scope (essentials only)", "visual_key": "pages_1"},
                {"label": "Standard v1 scope", "visual_key": "pages_5"},
                {"label": "Phased rollout over multiple milestones", "visual_key": "pages_many"},
            ],
        ),
        "other": (
            f"Could you clarify this point so we avoid assumptions{quoted}?",
            [
                {"label": "Include in v1 scope", "visual_key": "check"},
                {"label": "Leave out of v1 scope", "visual_key": "minus"},
                {"label": "Decide after kickoff", "visual_key": "cal_flex"},
            ],
        ),
    }

    body, raw_opts = library.get(slot, library["other"])
    return DraftedQuestion(slot=slot, body=body, rank=rank, options=sanitize_options(raw_opts))


def evaluate_typed_answer(slot: str, raw_text: str) -> tuple[str, list[GatedItem]]:
    """Evaluate a client's typed 'Something else' answer purely via the 14-row gate (no LLM)."""
    normalized = normalize_text(raw_text).strip()
    if not normalized:
        return "", []

    # Bare "no" / "none" -> Unclear
    if _BARE_NON_DECISION_RE.match(normalized):
        clause = Clause(id=1, text=normalized, start=0, end=len(normalized))
        item = GatedItem(
            clause_id=1,
            slot=slot,
            polarity=Polarity.INCLUDE,
            quote=normalized,
            start=0,
            end=len(normalized),
            status=Status.UNCLEAR,
            reason="Bare negative answer — please specify what to exclude or confirm",
            source=ItemSource.CLIENT_LINK,
        )
        return normalized, [item] if clause else []

    split = split_clauses(normalized)
    claims: list[dict[str, object]] = []
    for clause in split.clauses:
        # Split into comma / 'and' / 'or' sub-phrases for multi-point answers
        exc_match = _TYPED_EXCLUSION_RE.match(clause.text)
        if exc_match:
            target = exc_match.group(1).strip().rstrip(".")
            if target:
                claims.append(
                    {
                        "clause_id": clause.id,
                        "quote": target,
                        "slot": slot,
                        "polarity": "EXCLUDE",
                        "asserted": True,
                        "vague": False,
                    }
                )
                continue
        claims.append(
            {
                "clause_id": clause.id,
                "quote": clause.text,
                "slot": slot,
                "polarity": "INCLUDE",
                "asserted": True,
                "vague": False,
            }
        )

    gated, _ = evaluate_claims(split.clauses, claims, source=ItemSource.CLIENT_LINK)
    return normalized, gated


def find_contradicted_item_ids(
    new_slot: str,
    new_quote: str,
    new_polarity: Polarity,
    existing_confirmed: Sequence[dict[str, object]],
) -> list[str]:
    """Return IDs of existing Confirmed items contradicted by a new client answer."""
    contradicted: list[str] = []
    new_norm = normalize_for_match(new_quote)
    new_num = re.search(r"\b(\d+)\b", new_quote)
    new_date = re.search(
        r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*|"
        r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\s+\d{1,2})\b",
        new_quote,
        re.IGNORECASE,
    )

    for row in existing_confirmed:
        row_id = str(row["id"])
        row_slot = str(row["slot"])
        row_quote = str(row["quote"])
        row_pol = Polarity(str(row["polarity"]))
        row_norm = normalize_for_match(row_quote)

        # Opposite polarity on same normalized quote
        if row_norm == new_norm and row_pol != new_polarity:
            contradicted.append(row_id)
            continue

        # Different value in single-valued slots (pages, dates)
        if row_slot == new_slot and new_slot in SINGLE_VALUED_SLOTS and row_pol == new_polarity:
            if new_slot == "pages" and new_num:
                r_num = re.search(r"\b(\d+)\b", row_quote)
                if r_num and r_num.group(1) != new_num.group(1):
                    contradicted.append(row_id)
            elif new_slot == "dates" and new_date:
                r_date = re.search(
                    r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*|"
                    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\s+\d{1,2})\b",
                    row_quote,
                    re.IGNORECASE,
                )
                if r_date and normalize_for_match(r_date.group(0)) != normalize_for_match(
                    new_date.group(0)
                ):
                    contradicted.append(row_id)

    return contradicted
