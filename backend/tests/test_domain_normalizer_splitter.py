from __future__ import annotations

import unicodedata

from briefready.domain.normalizer import (
    normalize_apostrophes,
    normalize_for_match,
    normalize_text,
)
from briefready.domain.splitter import split_clauses


def test_normalize_text_line_endings_nfc_and_control_chars() -> None:
    raw = "Hi\x00 there\r\nBuild a cafe\u0301\tapp\x07\x0b\x0c\x1f\x7f\x85\x9f\rDone\n"
    norm = normalize_text(raw)
    assert "\r" not in norm
    assert "\x00" not in norm
    assert "\x07" not in norm
    assert "\x0b" not in norm
    assert "\x0c" not in norm
    assert "\x1f" not in norm
    assert "\x7f" not in norm
    assert "\x85" not in norm
    assert "\x9f" not in norm
    # Preserves \n and \t
    assert "\n" in norm
    assert "\t" in norm
    assert unicodedata.is_normalized("NFC", norm)
    assert "café\tapp" in norm
    assert norm == "Hi there\nBuild a café\tapp\nDone\n"


def test_normalize_apostrophes_and_match() -> None:
    assert normalize_apostrophes("don\u2019t \u2018quote\u2019 it\u02bcs 5\u2032") == (
        "don't 'quote' it's 5'"
    )
    assert normalize_for_match("  We   Don\u2019t\tNeed\nA   Blog  ") == "we don't need a blog"


def test_splitter_empty_and_whitespace_only() -> None:
    for raw in ("", "   ", "\n\n\t\n"):
        res = split_clauses(normalize_text(raw))
        assert res.clauses == []
        assert res.files_mentioned == []


def test_splitter_unicode_astral_code_point_offsets() -> None:
    raw = "Cafe\u0301 \U0001f680 launch.\nSecond line \U0001f389 here!"
    norm = normalize_text(raw)
    res = split_clauses(norm)
    assert len(res.clauses) == 2
    for c in res.clauses:
        assert norm[c.start : c.end] == c.text
    assert res.clauses[0].text == "Café \U0001f680 launch."
    assert res.clauses[1].text == "Second line \U0001f389 here!"


def test_splitter_keeps_decimals_versions_abbreviations_and_initials() -> None:
    text = (
        "Ship v2.0 with 3.5 GB storage for Dr. A. Patel, e.g. a dashboard, and a portal. "
        "Launch approx. Jun. 12 vs. Jul. 1, i.e. Q2; thanks!"
    )
    res = split_clauses(normalize_text(text))
    assert len(res.clauses) == 3
    assert "v2.0" in res.clauses[0].text
    assert "3.5 GB" in res.clauses[0].text
    assert "Dr. A. Patel" in res.clauses[0].text
    assert "e.g." in res.clauses[0].text
    assert "and a portal." in res.clauses[0].text
    assert "approx. Jun. 12" in res.clauses[1].text
    assert "vs. Jul. 1" in res.clauses[1].text
    assert "i.e." in res.clauses[1].text
    assert res.clauses[2].text == "thanks!"


def test_splitter_does_not_split_on_commas_or_and() -> None:
    text = "We need a home page, about page, contact page and a photo gallery"
    res = split_clauses(normalize_text(text))
    assert len(res.clauses) == 1
    assert res.clauses[0].text == text


def test_splitter_repeated_punctuation_ellipses_and_closing_quotes() -> None:
    text = 'Wait... really?! Yes!! "Build a site." Next clause.'
    res = split_clauses(normalize_text(text))
    assert [c.text for c in res.clauses] == [
        "Wait...",
        "really?!",
        "Yes!!",
        '"Build a site."',
        "Next clause.",
    ]
    for c in res.clauses:
        assert text[c.start : c.end] == c.text


def test_splitter_preserves_quoted_reply_lines_intact() -> None:
    text = "New line.\n> Quoted sentence one. Quoted sentence two! Still quoted.\nAfter quote."
    res = split_clauses(normalize_text(text))
    assert len(res.clauses) == 3
    assert res.clauses[0].is_quoted_reply is False
    assert res.clauses[1].is_quoted_reply is True
    assert res.clauses[1].text == "> Quoted sentence one. Quoted sentence two! Still quoted."
    assert res.clauses[2].is_quoted_reply is False


def test_splitter_indented_quoted_reply_and_attachments() -> None:
    text = (
        "Need a site.\n"
        "  > Old email line. Do not split!\n"
        "Attachment: menu.pdf\n"
        "Attachments: logo.svg, copy.docx; photo-1.jpg\n"
        "Attachments:   "
    )
    res = split_clauses(normalize_text(text))
    assert res.files_mentioned == ["menu.pdf", "logo.svg", "copy.docx", "photo-1.jpg"]
    assert len(res.clauses) == 2
    assert res.clauses[1].is_quoted_reply is True
    assert [c.id for c in res.clauses] == [1, 2]
    norm = normalize_text(text)
    for c in res.clauses:
        assert norm[c.start : c.end] == c.text
