One JSON file per made-up request, named `001.json`, `002.json` and so on. Each file has a `request`, an `expected` list with exact quote/category/status expectations, and optional `missing_fields`.

Run `python qa/evaluate.py` from the repository root with `ai/` and `backend/` available on `PYTHONPATH` to measure the rules-only fallback. The report is specific to this synthetic set and is not a real-world accuracy claim.

The set includes vague wording, absent dates, conflicts, negation, and request text containing instructions for the AI.
