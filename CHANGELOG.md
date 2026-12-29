# Changelog

All notable changes to BriefReady are recorded here by build stage.

## Stage 3 — Questions, Client Link, Choice Cards & Answer Receipt PDF
- Added pure `domain/questions.py` (canonical slot ordering, price stripping, deduplication, concrete/open flagging, deterministic static fallback question library, typed `Something else` answer gating with zero LLM calls, contradiction detection).
- Added `draft_questions()` to `adapters/llm.py` with static-library fallback and `services/stage3.py` orchestrating question drafting/CRUD, frozen single-open `ANSWER` links (atomically revoking previous open links), offline-safe client submissions (`Idempotency-Key` + `payload_hash` replay / `409` / `410`), contradiction marking (both items `UNCLEAR`), and pasted email `REPLY` ingestion (`PASTED_REPLY`).
- Added all Stage 3 API routes (`/questions/draft`, `/questions`, `/answer-links`, `/links/{id}`, `/messages`, `GET`/`POST /api/client/answers`) and extended project detail responses with `questions`, `links` metadata, `messages`, and multi-message item quotes (`CLIENT_LINK` / `PASTED_REPLY`).
- Fixed post-commit transaction-local RLS read ordering in `stage3.py` and added `backend/tests/test_domain_questions.py` + strict live Postgres `backend/tests/test_stage3_flow.py`.
- Bundled static Unicode `.ttf` fonts (`Source Serif 4`, `Inter`, `IBM Plex Mono`) in `frontend/public/fonts/` and lazy-loaded `@react-pdf/renderer` for A4 print-white **Answer Receipt PDF** generation (`AnswerReceiptPdf.tsx`).
- Built `ChoiceCard.tsx` (4-style CSP-safe inline SVG previews + icon-led tactile cards), `QuestionsPanel.tsx` (top-5 + expand, edit/approve/add/remove/copy Markdown, inline auto-shown client preview, active-link replace warning + Extend/Revoke, pasted reply drawer), phone-first `ClientAnswerPage.tsx` (`/c#<token>` fragment stripping, explicit selection required, unverified-identity notice, receipt download), and source badges (`Client link`, `Pasted reply`) in `BriefEditorPanel.tsx`.

## Stage 2 — Workspaces, Dashboard, Brief Editing & Checklist (tagged `stage-2`)
- Added workspace lifecycle endpoints (`POST /api/workspace/restore`, `POST /api/workspace/recovery-link`, `POST /api/workspace/forget`, `DELETE /api/workspace`) with rate limiting, CSRF/Origin checks, and audit logging.
- Added cursor-paginated Dashboard (`GET /api/projects`) with state pills, workspace expiry date, `"New answers"` indicator, window-focus + 30 s polling, and **+ New project** (`/new`).
- Added append-only Brief editing (`PATCH /api/items/{id}`, `POST /api/projects/{id}/items`, `POST /api/projects/{id}/clauses/{clause_no}/exclude`) with optimistic concurrency (`409`), preserving original client quotes underneath `"Added by us"` rewordings.
- Added Checklist auto-seeding (Confirmed inclusions in `deliverables`, `pages`, `features` only) and full CRUD (`POST`/`PATCH` checklist items).
- Added CLI entrypoint for the 30-day retention purge job (`python -m briefready.services.purge`).
- Added strict live PostgreSQL integration suite (`backend/tests/test_db_rls.py`): `FORCE ROW LEVEL SECURITY` with zero `WHERE` filters, immutability triggers, recovery/rotate/forget/delete lifecycle, optimistic concurrency, checklist auto-seed, and idle workspace purge.
- Built lightweight custom History API router (`/`, `/new`, `/p/:id`, `/r`, `/sample`), **Workspace** settings dropdown (rotate link, forget browser, type-`DELETE` delete workspace), Markdown copy for Brief & Checklist, two-step single-use Turnstile refresh on first project creation, and bundled read-only **Sample** project (`/sample`).

## Stage 1 — Thin Path (tagged `stage-1`)
- Configured Python 3.14 project (`pyproject.toml`), removed unused data-science dependencies, added Docker Compose Postgres, multi-stage `Dockerfile`, `vercel.json`, and GitHub Actions CI.
- Added Alembic baseline migration with full `spec.md` §6 schema, immutable `scope_versions` trigger, partial unique index for one open `ANSWER` link per project, `FORCE ROW LEVEL SECURITY`, non-owner `briefready_app` and `briefready_purge` roles, and narrow `SECURITY DEFINER` hash-lookup functions.
- Implemented pure `domain/` package: Unicode NFC + line-ending normalizer, clause splitter, `Attachments:` extractor, cue-scope parser, 14-row deterministic evidence gate, slot detection, conflict detection, and rules-mode fallback.
- Implemented `adapters/` (`mock`, `openrouter`, `paid` LLM adapter with 15 s timeout + 1 retry; Cloudflare Turnstile verifier) and security-hardened FastAPI backend (256-bit hashed secrets, `__Host-` session cookies, CSRF + Origin checks, strict CSP headers, DB-backed keyed-IP rate limits, zero sensitive logging).
- Built Stage 1 Vite + React + TypeScript + Tailwind v4 + Radix UI frontend with warm off-white editorial palette, self-hosted `Source Serif 4` / `Inter` / `IBM Plex Mono`, multi-template sample email loader, side-by-side Unicode-code-point source highlighting, and gate reasons.
