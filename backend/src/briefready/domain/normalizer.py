from __future__ import annotations

import re
import unicodedata

# Strip NUL and C0/C1 control chars except \n (0x0A) and \t (0x09)
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def normalize_text(raw: str) -> str:
    """Normalize line endings, strip control characters, and apply Unicode NFC."""
    unified = raw.replace("\r\n", "\n").replace("\r", "\n")
    cleaned = _CONTROL_CHARS_RE.sub("", unified)
    return unicodedata.normalize("NFC", cleaned)


def normalize_apostrophes(text: str) -> str:
    """Normalize curly/typographic apostrophes and quotes to straight ASCII."""
    return (
        text.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u02bc", "'")
        .replace("\u2032", "'")
    )


def normalize_for_match(text: str) -> str:
    """Lowercase, normalize apostrophes, and collapse whitespace for deterministic comparisons."""
    s = normalize_apostrophes(text).lower()
    return re.sub(r"\s+", " ", s).strip()
