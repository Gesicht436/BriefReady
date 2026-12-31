from briefready_ai.schema import Candidate


def test_quote_is_optional():
    assert Candidate(id="p1", category="date", text="Deadline").quote is None
