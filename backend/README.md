# Backend (owner: Mayank Anand)

## Your job
The evidence gate, the API, the database and the secure links.

## Folders
| Folder | What goes in it |
|---|---|
| `app/domain/` | Gate rules and receipts. Pure code: no database, network or AI |
| `app/services/` | Joins AI, gate and database |
| `app/api/` | HTTP routes. Keep them thin |
| `app/db/` | Tables and queries |
| `app/security/` | Link tokens, input limits, rate limits |
| `tests/` | Your tests |

## API to build
| Method and path | Who calls it | Does |
|---|---|---|
| `POST /api/briefs` | owner | Takes `{text}`, returns the brief and an owner token |
| `GET /api/briefs/{id}` | owner | Read the brief (`X-Owner-Token` header) |
| `PATCH /api/briefs/{id}` | owner | Edit points, approve cards |
| `POST /api/briefs/{id}/share` | owner | Make a client token |
| `GET /api/answer` | client | Approved cards only (`X-Client-Token` header) |
| `POST /api/answer` | client | Save the chosen options |

In the client link, put the token after `#` so it stays out of server logs.

## Implemented behavior
- `POST /api/briefs` returns `{brief, owner_token}`; request text is limited to 12,000 characters.
- Owner reads and edits require `X-Owner-Token`; only its SHA-256 hash is stored.
- Point edits are gated against the original request again. The backend ignores client-supplied status and reason values.
- Core categories not found in extraction are returned as Missing points with `quote: null`; a quoted point that fails evidence checks remains Unclear.
- Sharing requires an approved choice card and returns a client token; `/api/answer` exposes approved cards only.
- SQLite is the local default. Set `DATABASE_URL` to a PostgreSQL SQLAlchemy URL to use the compose database.
- A process-local per-IP limit applies to API routes; use a shared limiter before a multi-worker deployment.

Run the backend tests from the repository root with `PYTHONPATH=backend;ai` and `python -m pytest -q -c backend/pytest.ini backend/tests`.

## Order of work
1. Stage 1: `domain/gate.py` with tests.
2. Stage 2: `POST /api/briefs`.
3. Stage 5: tokens and answer routes.
4. Stage 6: receipts.

## Current limit
The evidence gate is conservative but rule-based. It checks exact source text, the containing sentence, warning terms, added tokens, and some conflicting dates/negations; it can miss subtle contradictions, sarcasm, or paraphrases. Confirmed is evidence-backed, not guaranteed true. The default rate limiter is process-local.
