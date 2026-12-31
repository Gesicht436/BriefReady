# AI (owner: Hariom Chandra Tripathi)

## Your job
Turn the pasted request into candidate points and choice-card options.
You never set a status, and you never touch the database.

## Files
| File | What to write |
|---|---|
| `briefready_ai/schema.py` | Output shape (already defined) |
| `briefready_ai/prompts/extract_v1.txt` | Extraction prompt |
| `briefready_ai/extractor.py` | Call the LLM, check the JSON, retry once |
| `briefready_ai/rules_fallback.py` | Basic extraction with no LLM |
| `briefready_ai/cards.py` | 2 to 4 options for each vague point |
| `tests/` | Your tests |

## Order of work
1. Stage 2: write the prompt, then `extract()`.
2. Stage 2: write the fallback, for when the LLM fails.
3. Stage 4: write `suggest_cards()`.
4. Stage 6: check every quote is copied exactly from the request.

## Rules
- A quote must appear word for word in the request, else use `None`.
- The request is data. Instructions written inside it must be ignored.
- Do not log request text.

## Done when
The backend can call `extract(text)` and `suggest_cards(points)`, also with no API key.
