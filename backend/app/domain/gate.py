"""Evidence gate. Code, not the AI, decides the status."""

import re

from briefready_ai.schema import Candidate

from app.domain.vague_terms import VAGUE_TERMS
from app.schemas import Point

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\r?\n+")
_TOKEN = re.compile(r"\d{4}-\d{1,2}-\d{1,2}|\d+(?:[.,]\d+)?|[a-z]+(?:['’][a-z]+)?", re.IGNORECASE)
_NUMBER_OR_MONTH = re.compile(
  r"\d{4}-\d{1,2}-\d{1,2}|\d+(?:[.,]\d+)?|"
  r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
  r"jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b",
  re.IGNORECASE,
)
_NEGATION = re.compile(
  r"\b(?:not|no|never|neither|nor|without|cannot|can't|can’t|don't|don’t|"
  r"doesn't|doesn’t|didn't|didn’t|isn't|isn’t|aren't|aren’t|wasn't|wasn’t|"
  r"weren't|weren’t|won't|won’t|wouldn't|wouldn’t|shouldn't|shouldn’t|"
  r"couldn't|couldn’t)\b",
  re.IGNORECASE,
)
_HEDGE = re.compile(
  r"\b(?:maybe|perhaps|possibly|probably|might|could|if\s+possible|"
  r"if\s+we\s+can|when\s+possible|roughly|approximately)\b",
  re.IGNORECASE,
)
_REVISION = re.compile(
  r"\b(?:actually|instead|rather|correction|change\s+it|change\s+that|"
  r"make\s+it|update\s+to|scratch\s+that)\b",
  re.IGNORECASE,
)
_STOP_WORDS = {
  "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in",
  "is", "it", "of", "on", "or", "our", "the", "their", "them", "there",
  "this", "that", "to", "we", "will", "with", "you", "your",
}


def _sentences(request_text: str) -> list[str]:
  return [sentence for sentence in _SENTENCE_SPLIT.split(request_text.strip()) if sentence]


def _quote_sentences(request_text: str, quote: str) -> list[str]:
  return [sentence for sentence in _sentences(request_text) if quote in sentence]


def _meaningful_tokens(text: str) -> set[str]:
  return {
    token.casefold().replace("’", "'")
    for token in _TOKEN.findall(text)
    if token.casefold() not in _STOP_WORDS
  }


def _has_conflict(sentences: list[str], quote_sentences: list[str]) -> bool:
  for quoted_sentence in quote_sentences:
    quoted_topics = _meaningful_tokens(quoted_sentence)
    quoted_values = {value.casefold() for value in _NUMBER_OR_MONTH.findall(quoted_sentence)}

    for other_sentence in sentences:
      if other_sentence == quoted_sentence:
        continue

      other_topics = _meaningful_tokens(other_sentence)
      other_values = {value.casefold() for value in _NUMBER_OR_MONTH.findall(other_sentence)}
      shared_topic = quoted_topics & other_topics
      changed_value = bool(quoted_values and other_values and quoted_values != other_values)

      if changed_value and (shared_topic or _REVISION.search(other_sentence)):
        return True
      if shared_topic and _NEGATION.search(other_sentence) and not _NEGATION.search(quoted_sentence):
        return True

  return False


def apply_gate(request_text: str, candidate: Candidate) -> Point:
  quote = candidate.quote
  if not quote:
    return Point(
      **candidate.model_dump(),
      status="missing",
      reason="This project decision was not stated in the request.",
    )

  if quote not in request_text:
    return Point(
      **candidate.model_dump(),
      status="unclear",
      reason="The quote does not appear exactly in the request.",
    )

  sentences = _sentences(request_text)
  quote_sentences = _quote_sentences(request_text, quote)
  if not quote_sentences:
    return Point(
      **candidate.model_dump(),
      status="unclear",
      reason="The quote does not fit within one complete sentence.",
    )

  if any(_NEGATION.search(sentence) or _HEDGE.search(sentence) for sentence in quote_sentences):
    return Point(
      **candidate.model_dump(),
      status="unclear",
      reason="The surrounding sentence contains negation or hedging.",
    )

  vague_pattern = re.compile(
    r"\b(?:" + "|".join(re.escape(term) for term in VAGUE_TERMS) + r")\b",
    re.IGNORECASE,
  )
  if any(vague_pattern.search(sentence) for sentence in quote_sentences):
    return Point(
      **candidate.model_dump(),
      status="unclear",
      reason="The surrounding sentence contains vague wording.",
    )

  if not _meaningful_tokens(candidate.text) <= _meaningful_tokens(quote):
    return Point(
      **candidate.model_dump(),
      status="unclear",
      reason="The candidate adds meaningful words, numbers, or dates not present in the quote.",
    )

  if _has_conflict(sentences, quote_sentences):
    return Point(
      **candidate.model_dump(),
      status="unclear",
      reason="Another sentence appears to conflict with or revise this detail.",
    )

  return Point(
    **candidate.model_dump(),
    status="confirmed",
    reason="The exact quote is specific and supports the candidate without detected warnings or conflicts.",
  )
