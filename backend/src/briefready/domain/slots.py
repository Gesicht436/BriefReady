from __future__ import annotations

import re
from collections.abc import Sequence

SLOT_ORDER: tuple[str, ...] = (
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
    "budget",
    "other",
)

CORE_SLOTS: tuple[str, ...] = (
    "deliverables",
    "dates",
    "definition_of_done",
    "goal",
    "constraints",
    "responsibilities",
)

SINGLE_VALUED_SLOTS: frozenset[str] = frozenset({"pages", "dates"})

DELIVERABLE_TYPES: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "website": (
        ("website", "site", "landing page", "web page"),
        ("features", "pages", "content_provider", "design_direction", "hosting_upkeep"),
    ),
    "app": (
        ("app", "application", "dashboard", "portal"),
        ("features", "content_provider", "design_direction", "hosting_upkeep"),
    ),
    "design": (
        ("logo", "poster", "flyer", "banner", "brand identity"),
        ("content_provider", "design_direction"),
    ),
    "writing": (
        ("blog post", "article", "copywriting"),
        (),
    ),
}


def detect_deliverable_types(text: str) -> list[str]:
    """Detect all deliverable types present by keyword (types combine)."""
    low = text.lower()
    matched: list[str] = []
    for dtype, (keywords, _) in DELIVERABLE_TYPES.items():
        if any(re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", low) for kw in keywords):
            matched.append(dtype)
    return matched


def relevant_slots_for_text(text: str, mentioned_slots: Sequence[str] = ()) -> list[str]:
    """Return ordered relevant slots for a request (budget only if mentioned/added)."""
    relevant: set[str] = set(CORE_SLOTS)
    for dtype in detect_deliverable_types(text):
        _, extra = DELIVERABLE_TYPES[dtype]
        relevant.update(extra)
    if "budget" in mentioned_slots or re.search(
        r"(?:\bbudget\b|[$₹£€]|\b(?:usd|inr|eur|gbp|rs\.?)(?!\w))", text, re.I
    ):
        relevant.add("budget")
    return [slot for slot in SLOT_ORDER if slot in relevant]


def compute_missing_slots(
    text: str,
    covered_slots: Sequence[str],
    *,
    mentioned_slots: Sequence[str] = (),
) -> list[str]:
    """Compute Missing slots dynamically (never stored to prevent stale rows)."""
    covered = set(covered_slots)
    return [
        slot
        for slot in relevant_slots_for_text(text, mentioned_slots=mentioned_slots)
        if slot not in covered and slot != "other"
    ]
