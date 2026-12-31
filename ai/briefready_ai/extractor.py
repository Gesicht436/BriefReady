import json
import os
from importlib.resources import files
from urllib.request import Request, urlopen

from pydantic import ValidationError

from .rules_fallback import extract_with_rules
from .schema import Candidate

_PROMPT = files("briefready_ai").joinpath("prompts/extract_v1.txt").read_text(encoding="utf-8")
_DEFAULT_MODEL = "gpt-4o-mini"
_DEFAULT_BASE_URL = "https://api.openai.com/v1"


def _call_llm(request_text: str, *, retry: bool = False) -> str:
    api_key = os.getenv("BRIEFREADY_LLM_API_KEY")
    if not api_key:
        raise RuntimeError("LLM is not configured")

    messages = [
        {"role": "system", "content": _PROMPT},
        {"role": "user", "content": request_text},
    ]
    if retry:
        messages.append(
            {
                "role": "user",
                "content": "The prior response was invalid. Return a fresh response matching the required JSON format exactly.",
            }
        )

    base_url = os.getenv("BRIEFREADY_LLM_BASE_URL", _DEFAULT_BASE_URL).rstrip("/")
    payload = json.dumps(
        {"model": os.getenv("BRIEFREADY_LLM_MODEL", _DEFAULT_MODEL), "messages": messages}
    ).encode("utf-8")
    http_request = Request(
        f"{base_url}/chat/completions",
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urlopen(http_request, timeout=30) as response:
        body = json.loads(response.read().decode("utf-8"))
    return body["choices"][0]["message"]["content"]


def _parse_candidates(response_text: str, request_text: str) -> list[Candidate]:
    payload = json.loads(response_text)
    if not isinstance(payload, list):
        raise ValueError("Expected a JSON array of candidate points")

    candidates = [Candidate.model_validate(item) for item in payload]
    return [
        candidate
        if candidate.quote is None or candidate.quote in request_text
        else candidate.model_copy(update={"quote": None})
        for candidate in candidates
    ]


def extract(request_text: str) -> list[Candidate]:
    """Return candidate points. Falls back to rules if the LLM fails."""
    if not os.getenv("BRIEFREADY_LLM_API_KEY"):
        return extract_with_rules(request_text)

    for attempt in range(2):
        try:
            response_text = _call_llm(request_text, retry=attempt == 1)
            return _parse_candidates(response_text, request_text)
        except Exception:
            if attempt == 1:
                break

    return extract_with_rules(request_text)
