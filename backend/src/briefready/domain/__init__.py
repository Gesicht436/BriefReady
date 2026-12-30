"""Pure domain package: zero I/O, zero imports from api/services/adapters/db."""

from briefready.domain.gate import RULE_VERSION, evaluate_claims
from briefready.domain.matcher import (
    ChangeOutcome,
    ChangeProposal,
    LockedItemRef,
    classify_change,
    extract_locked_items,
)
from briefready.domain.models import (
    Clause,
    ClauseCoverage,
    GatedItem,
    ItemSource,
    Polarity,
    ProposedClaim,
    Status,
)
from briefready.domain.normalizer import normalize_text
from briefready.domain.rules_fallback import extract_rules_claims
from briefready.domain.slots import (
    SLOT_ORDER,
    compute_missing_slots,
    detect_deliverable_types,
    relevant_slots_for_text,
)
from briefready.domain.splitter import split_clauses

__all__ = [
    "RULE_VERSION",
    "SLOT_ORDER",
    "ChangeOutcome",
    "ChangeProposal",
    "Clause",
    "ClauseCoverage",
    "GatedItem",
    "ItemSource",
    "LockedItemRef",
    "Polarity",
    "ProposedClaim",
    "Status",
    "classify_change",
    "compute_missing_slots",
    "detect_deliverable_types",
    "evaluate_claims",
    "extract_locked_items",
    "extract_rules_claims",
    "normalize_text",
    "relevant_slots_for_text",
    "split_clauses",
]
