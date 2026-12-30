from __future__ import annotations

import re

from briefready.domain.models import Clause, SplitResult

_ATTACHMENTS_PREFIX_RE = re.compile(r"^\s*attachments?\s*:\s*(.*)$", re.IGNORECASE)

_ABBREVIATIONS = frozenset(
    {
        "mr",
        "mrs",
        "ms",
        "dr",
        "prof",
        "sr",
        "jr",
        "st",
        "e.g",
        "i.e",
        "etc",
        "vs",
        "approx",
        "min",
        "max",
        "jan",
        "feb",
        "mar",
        "apr",
        "jun",
        "jul",
        "aug",
        "sep",
        "sept",
        "oct",
        "nov",
        "dec",
    }
)


def _is_abbreviation(text: str, dot_index: int) -> bool:
    """Return True if the period at dot_index terminates a known abbreviation or decimal."""
    prev_char = text[dot_index - 1] if dot_index > 0 else ""
    next_char = text[dot_index + 1] if dot_index + 1 < len(text) else ""
    # Decimal number like 3.5 or version v2.0
    if prev_char.isdigit() and next_char.isdigit():
        return True
    # Initials or abbreviation token before dot
    start = dot_index
    while start > 0 and (text[start - 1].isalpha() or text[start - 1] == "."):
        start -= 1
    token = text[start:dot_index].lower()
    if token in _ABBREVIATIONS:
        return True
    # Single-letter initial like "A."
    return len(token) == 1 and token.isalpha()


def _emit_clause(clauses: list[Clause], source: str, raw_start: int, raw_end: int) -> None:
    """Trim outer whitespace while keeping exact Unicode code-point offsets into source."""
    s, e = raw_start, raw_end
    while s < e and source[s].isspace():
        s += 1
    while e > s and source[e - 1].isspace():
        e -= 1
    if s == e:
        return
    text = source[s:e]
    is_quoted = text.lstrip().startswith(">")
    clauses.append(
        Clause(
            id=len(clauses) + 1,
            text=text,
            start=s,
            end=e,
            is_quoted_reply=is_quoted,
        )
    )


def split_clauses(normalized_text: str) -> SplitResult:
    """Split normalized message text into numbered clauses and extract Attachments lines."""
    clauses: list[Clause] = []
    files_mentioned: list[str] = []

    offset = 0
    for line in normalized_text.splitlines(keepends=True):
        line_no_nl = line.rstrip("\n")
        attach_match = _ATTACHMENTS_PREFIX_RE.match(line_no_nl)
        if attach_match:
            listed = attach_match.group(1).strip()
            if listed:
                for entry in re.split(r"[,;]", listed):
                    cleaned = entry.strip()
                    if cleaned:
                        files_mentioned.append(cleaned)
            offset += len(line)
            continue

        # Quoted reply lines stay intact as single clauses so gate row 3 catches them
        if line_no_nl.lstrip().startswith(">"):
            _emit_clause(clauses, normalized_text, offset, offset + len(line_no_nl))
            offset += len(line)
            continue

        seg_start = offset
        length = len(line_no_nl)
        i = 0
        while i < length:
            ch = line_no_nl[i]
            abs_i = offset + i
            if ch in {";", "!", "?"}:
                # Consume repeated punctuation like "!!" or "?!"
                j = i + 1
                while j < length and line_no_nl[j] in {";", "!", "?", "."}:
                    j += 1
                _emit_clause(clauses, normalized_text, seg_start, offset + j)
                seg_start = offset + j
                i = j
                continue
            if ch == ".":
                if _is_abbreviation(normalized_text, abs_i):
                    i += 1
                    continue
                next_ch = line_no_nl[i + 1] if i + 1 < length else ""
                # Ellipsis or sentence end (end of line or followed by whitespace/quote)
                if next_ch == ".":
                    j = i + 1
                    while j < length and line_no_nl[j] == ".":
                        j += 1
                    _emit_clause(clauses, normalized_text, seg_start, offset + j)
                    seg_start = offset + j
                    i = j
                    continue
                if next_ch == "" or next_ch.isspace() or next_ch in {'"', "'", "\u201d", ")"}:
                    end_i = i + 1
                    while end_i < length and line_no_nl[end_i] in {'"', "'", "\u201d", ")"}:
                        end_i += 1
                    _emit_clause(clauses, normalized_text, seg_start, offset + end_i)
                    seg_start = offset + end_i
                    i = end_i
                    continue
            i += 1

        _emit_clause(clauses, normalized_text, seg_start, offset + length)
        offset += len(line)

    return SplitResult(clauses=clauses, files_mentioned=files_mentioned)
