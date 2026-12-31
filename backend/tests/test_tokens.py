from app.security.tokens import create_token, token_hash, token_matches


def test_tokens_are_random_and_hashes_match_only_the_original():
    first = create_token()
    second = create_token()

    assert first != second
    assert token_hash(first) != first
    assert token_matches(first, token_hash(first))
    assert not token_matches(second, token_hash(first))