import re

from .schema import Candidate

_PHRASE_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "date",
        re.compile(
            r"\b(?:ASAP|as soon as possible|by\s+(?:\w+\s+\d{1,2}(?:,\s*\d{4})?|\d{1,2}/\d{1,2}/\d{2,4})|"
            r"within\s+\d+\s+(?:days?|weeks?|months?)|\d{4}-\d{2}-\d{2})\b",
            re.IGNORECASE,
        ),
    ),
    (
        "responsibility",
        re.compile(
            r"\b(?:client|we|I|you|team)\s+(?:will|must|should|can)\s+"
            r"(?:provide|supply|write|create|deliver|maintain|handle)\b[^,.;!?]*",
            re.IGNORECASE,
        ),
    ),
    (
        "constraint",
        re.compile(
            r"\b(?:budget|budget of|under\s+\$?\d+|at most\s+\$?\d+|only|no|must use|use\s+(?:WordPress|Shopify|React))\b[^,.;!?]*",
            re.IGNORECASE,
        ),
    ),
    (
        "constraint",
        re.compile(r"\b(?:modern|simple|clean|user friendly)\b", re.IGNORECASE),
    ),
    (
        "feature",
        re.compile(
            r"\b(?:must|should|needs? to|has to|include|includes|support|supports|allow|allows|enable|enables)\b[^,.;!?]*|"
            r"\b(?:simple to use|mobile-friendly|responsive|accessible)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "deliverable",
        re.compile(
            r"\b(?:website|web site|landing page|web page|pages?|web app|mobile app|application|dashboard|"
            r"online store|e-commerce site|logo|report|brochure)\b",
            re.IGNORECASE,
        ),
    ),
)


def extract_with_rules(request_text: str) -> list[Candidate]:
    """Return only recognizable phrases copied from the request."""
    candidates: list[Candidate] = []
    seen: set[tuple[str, str]] = set()

    for category, pattern in _PHRASE_RULES:
        for match in pattern.finditer(request_text):
            phrase = match.group(0).strip()
            key = (category, phrase.casefold())
            if key in seen:
                continue
            seen.add(key)
            candidates.append(
                Candidate(
                    id=f"rule-{len(candidates) + 1}",
                    category=category,
                    text=phrase,
                    quote=phrase,
                )
            )

    return candidates
