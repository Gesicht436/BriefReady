from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Polarity(StrEnum):
    INCLUDE = "INCLUDE"
    EXCLUDE = "EXCLUDE"


class Status(StrEnum):
    CONFIRMED = "CONFIRMED"
    UNCLEAR = "UNCLEAR"


class ItemSource(StrEnum):
    CLIENT_MESSAGE = "CLIENT_MESSAGE"
    PASTED_REPLY = "PASTED_REPLY"
    CLIENT_LINK = "CLIENT_LINK"


class ClauseCoverage(StrEnum):
    USED = "USED"
    VAGUE = "VAGUE"
    NOT_USED = "NOT_USED"


@dataclass(frozen=True, slots=True)
class Clause:
    id: int
    text: str
    start: int  # Unicode code-point offset (inclusive)
    end: int  # Unicode code-point offset (exclusive)
    is_quoted_reply: bool = False


@dataclass(frozen=True, slots=True)
class SplitResult:
    clauses: list[Clause]
    files_mentioned: list[str]


@dataclass(frozen=True, slots=True)
class ProposedClaim:
    clause_id: int
    quote: str
    slot: str
    polarity: Polarity = Polarity.INCLUDE
    asserted: bool = True
    vague: bool = False
    source: ItemSource = ItemSource.CLIENT_MESSAGE


@dataclass(frozen=True, slots=True)
class GatedItem:
    clause_id: int
    slot: str
    polarity: Polarity
    quote: str
    start: int
    end: int
    status: Status
    reason: str | None
    source: ItemSource
