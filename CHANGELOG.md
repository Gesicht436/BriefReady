# Changelog

All notable changes to BriefReady are recorded here by build stage.

## Stage 6 — Evaluation Harness, Accessibility Audit & Documentation
- Added frozen synthetic evaluation set (`eval/dataset.json` v`1.0.0-frozen`: 40 client requests + 15 follow-ups) and benchmark runner (`eval/run_eval.py`) comparing `rules_only`, `briefready_live` (OpenRouter + 14-row gate), and `plain_prompt_baseline` (same model, no gate).
- Recorded real evaluation results in `eval/results.json` and `TEST_REPORT.md`: `rules_only` achieved **86.2% recall (50/58), 0 wrong Confirmed, p95 3.64 ms**; follow-up matcher achieved **100.0% (15/15)**; under free-tier OpenRouter timeouts/429s, `briefready_live` fell back cleanly on 40/40 requests (maintaining 86.2% recall, 0 wrong Confirmed) while `plain_prompt_baseline` errored/timed out on 37/40 requests (10.3% recall).
- Ran live Chrome WCAG 2.1 AA keyboard & accessibility audit and fixed all 5 P1 + P2 issues: Checklist checkbox/input labels, inline Question Edit labels, placeholder contrast (3.15:1 → 6.05:1), `--color-line-strong` UI border contrast (`#c7beb1` → `#8c8276`), notice landmark region, `aria-pressed` on highlights, dialog Escape focus restoration, `sr-only` mini-checklist text, disambiguated `Approve question N` labels, `name` attributes, and ≥26–28px tap targets.
- Updated `README.md` and `TEST_REPORT.md` with setup instructions, real evaluation metrics, security/failure testing summary, and accessibility audit results.

## Stage 5 — Change Receipts (tagged `stage-5`)
- Added pure domain change matcher (`backend/src/briefready/domain/matcher.py`) classifying follow-up claims in order: `REPEAT`, `CHANGED`, `REMOVES`, `NEW`, `REVIEW` (with stopword-filtered shared-word pre-selection).
- Added `services/stage5.py` and `PATCH /api/changes/{id}` for atomic change decisions: linking `superseded_by`, creating a new immutable `scope_versions` snapshot on every `ACCEPTED` change (including `REPEAT`), revoking older unused approval links, and logging content-free `change_decided` telemetry.
- Updated `ingest_pasted_reply` so both `REPLY` and `FOLLOWUP` persist their true `kind`, diff against the latest locked scope version, and delegate unapproved question drafting for `UNCLEAR` follow-up claims to `LLMAdapter.draft_questions()` outside DB transactions.
- Fixed `rules_fallback.py` to skip deliverable keywords inside excluded spans, and synced live Brief (`load_full_project`) to exclude `PENDING`/`REJECTED` follow-up items and `superseded` old items.
- Built `HistoryPanel.tsx` and lazy-loaded print-white A4 `ChangeReceiptPdf.tsx`; verified end-to-end in live Chrome QA and fixed P1/P2 polish findings (`b868ed7`).

## Stage 4 — Scope Lock, Final PDF & Approvals (tagged `stage-4`)
- Added `services/stage4.py` and Stage 4 API endpoints: atomic immutable scope version locking (`POST /api/projects/{id}/scope-versions`, revoking older unused `APPROVE_SCOPE` links), 30-day approval links (`POST /api/scope-versions/{id}/approval-links`), manual pasted-reply approval recording (`POST /api/scope-versions/{id}/approvals`), unified link-purpose check (`GET /api/client/link`), and offline-safe approval submission (`GET`/`POST /api/client/approval` with `Idempotency-Key`, required comment when requesting changes, `409`/`410`).
- Extended `load_full_project` with `scope_versions`, nested `approvals`, open approval link metadata, and accurate project states (`approved` / `locked` / `new_answers` / `waiting` / `draft`).
- Added strict live Postgres integration tests (`backend/tests/test_stage4_flow.py`): immutability after edits, auto-revocation of prior unused approval links on newer version lock, cross-workspace `404`, offline approval `Idempotency-Key` replay/`409`/`410`, required comment validation, and `PASTED_REPLY` approval recording.
- Built lazy-loaded A4 print-white **Final Scope PDF** (`frontend/src/pdf/ScopePdf.tsx`, `<slug>-scope-v<seq>.pdf`) from immutable `scope_versions.content` JSON with prominent open/`To be confirmed` callout and separate **"Proposed by the freelancer"** section.
- Built `ScopePanel.tsx`, unified StrictMode-safe `/c#` `ClientLinkRouter.tsx`, and phone-first `ClientApprovalPage.tsx` (2-button decision selector, nothing preselected, required comment for `Request changes`, PDF download, receipt view).
- Unified link-expiry date formatting (`28 Jan 2027`) in `QuestionsPanel.tsx` and verified all Stage 4 flows + PDF rendering live in Chrome (6/6 PASS, 0 CSP/WASM/font errors).

## Stage 3 — Questions, Client Link, Choice Cards & Answer Receipt PDF (tagged `stage-3`)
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
