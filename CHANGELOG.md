# Changelog

All notable changes to BriefReady are recorded here by build stage.

## Stage 2 — Workspaces, Dashboard, Brief Editing & Checklist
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
