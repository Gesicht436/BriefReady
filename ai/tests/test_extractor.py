import json

from briefready_ai import extractor


def test_extract_parses_candidates_and_drops_inexact_quote(monkeypatch):
    monkeypatch.setenv("BRIEFREADY_LLM_API_KEY", "test-key")
    response = json.dumps(
        [
            {
                "id": "p1",
                "category": "deliverable",
                "text": "website",
                "quote": "a modern website",
            },
            {
                "id": "p2",
                "category": "date",
                "text": "ASAP",
                "quote": "next week",
            },
        ]
    )
    monkeypatch.setattr(extractor, "_call_llm", lambda *_args, **_kwargs: response)

    result = extractor.extract("Build a modern website ASAP.")

    assert [point.quote for point in result] == ["a modern website", None]
    assert all(not hasattr(point, "status") for point in result)


def test_extract_retries_invalid_json_once(monkeypatch):
    monkeypatch.setenv("BRIEFREADY_LLM_API_KEY", "test-key")
    responses = iter(("not json", '[{"id":"p1","category":"feature","text":"login","quote":null}]'))
    calls = []

    def fake_llm(request_text, *, retry=False):
        calls.append((request_text, retry))
        return next(responses)

    monkeypatch.setattr(extractor, "_call_llm", fake_llm)

    result = extractor.extract("Add login.")

    assert len(result) == 1
    assert [retry for _, retry in calls] == [False, True]


def test_extract_uses_rules_after_second_invalid_response(monkeypatch):
    monkeypatch.setenv("BRIEFREADY_LLM_API_KEY", "test-key")
    calls = []

    def invalid_llm(request_text, *, retry=False):
        calls.append(retry)
        return "not json"

    monkeypatch.setattr(extractor, "_call_llm", invalid_llm)

    result = extractor.extract("Build a website ASAP.")

    assert calls == [False, True]
    assert [(point.category, point.text, point.quote) for point in result] == [
        ("date", "ASAP", "ASAP"),
        ("deliverable", "website", "website"),
    ]


def test_extract_uses_rules_without_api_key(monkeypatch):
    monkeypatch.delenv("BRIEFREADY_LLM_API_KEY", raising=False)

    result = extractor.extract("Build a dashboard.")

    assert result[0].quote == "dashboard"