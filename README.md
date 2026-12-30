# BriefReady

**Don't just ask. Let the client choose.**

BriefReady turns vague client emails and chat messages into quote-backed briefs, mobile-first client choice cards, immutable versioned scope PDFs, and tracked change receipts — **with zero login or account creation**.

> **Product rule:** BriefReady never presents an assumption, AI suggestion, or freelancer addition as client-confirmed. Unanswered items always show **To be confirmed**.

---

## Architecture

```text
Browser (React 19 + TypeScript)                 Client browser (same app, /c#<token>)
  dashboard, brief/checklist/questions,           answer choice cards & scope approval,
  scope lock, change receipts, A4 PDFs            client-side A4 receipt & scope PDFs
              │ HTTPS, same origin                            │ HTTPS + Bearer link token
              ▼                                               ▼
FastAPI  ── api/        routing, schemas, sessions, CSRF, Origin, rate limits, ASGI 64 KB cap
         ── services/   workspaces, projects, analysis, links, scope, changes, purge
         ── domain/     normalizer, splitter, cue_scope, gate, slots, questions, matcher (pure)
         ── adapters/   llm (mock | openrouter prototype | live paid), Cloudflare Turnstile
         ── db/         SQLAlchemy queries, Alembic migrations, RLS policies
              │
              ▼
        PostgreSQL 17 (FORCE ROW LEVEL SECURITY, least-privilege roles)
```

Dependencies point strictly inward: `api → services → domain`. `domain/` has **zero I/O** and imports nothing from `api`, `services`, `adapters`, or `db`.

### Key Design Decisions
- **Model proposes, code decides:** The LLM extracts candidate claims; the 14-row deterministic `domain/gate.py` checks quote presence, duplicates, quoted replies, questions, non-answers, hedges, conditions, negation scope, references, attachments, vague terms, relative dates, and conflicts.
- **No login anywhere:** Access comes from 256-bit random secrets (only SHA-256 hashes stored): `__Host-` HttpOnly/Secure/SameSite=Lax session cookie, one-time `/r#<key>` recovery link, and single-open frozen `/c#<token>` client links.
- **Strict tenant isolation:** Every tenant table enforces PostgreSQL `FORCE ROW LEVEL SECURITY` under non-owner `briefready_app` (`NOSUPERUSER`, `NOBYPASSRLS`) with `SET LOCAL app.workspace_id`. Hash lookups use narrow `SECURITY DEFINER` functions revoked from `PUBLIC`.
- **Immutable versions & append-only edits:** `scope_versions` and `item_events` block `UPDATE` via PostgreSQL triggers. Every accepted change creates a new immutable scope version and revokes older unused approval links.
- **Browser-side A4 PDFs:** Answer Receipt, Final Scope, and Change Receipt PDFs render in the browser via lazy-loaded `@react-pdf/renderer` with 9 bundled static Unicode `.ttf` fonts under strict `'self'` CSP (zero server file storage).
- **Graceful AI failure handling:** External model calls never run inside DB transactions and are capped at 15 s total (including one 5xx retry). Timeouts, failures, or daily global cap exhaustion fall back cleanly to deterministic rules mode and the 13-slot static question library.

---

## Local Setup

### Prerequisites
- Python **3.14** + [`uv`](https://docs.astral.sh/uv/)
- Node.js **26** (or 22+)
- Docker Desktop (for local PostgreSQL 17)

### 1. Environment & Database
```powershell
Copy-Item .env.example .env
docker compose up -d
uv sync --group dev
.venv\Scripts\alembic.exe upgrade head
```

Default `.env.example` uses `AI_MODE=mock` and Cloudflare's official always-pass Turnstile test keys (`1x00000000000000000000AA`). To test live OpenRouter extraction, set `AI_MODE=prototype` and paste your own `OPENROUTER_API_KEY` into `.env`. Never commit `.env`.

### 2. Build Frontend & Run Server
```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run build
Set-Location ..
.venv\Scripts\uvicorn.exe briefready.main:app --host 127.0.0.1 --port 8000
```
Open `http://127.0.0.1:8000`.

### 3. Tests, Lint, Typecheck & Evaluation
```powershell
.venv\Scripts\ruff.exe check backend/src backend/tests
.venv\Scripts\ruff.exe format --check backend/src backend/tests
.venv\Scripts\mypy.exe
.venv\Scripts\pytest.exe -v
.venv\Scripts\python.exe eval/run_eval.py
```

---

## Deployment
Single-container deployment via [Dockerfile](Dockerfile) (multi-stage: Node 26 builds `frontend/dist`, Python 3.14 FastAPI serves both API and SPA on the same origin) and [vercel.json](vercel.json) (Vercel Services + daily `/api/internal/purge` schedule). Production requires Neon/PostgreSQL with `briefready_app` and `briefready_purge` roles, `COOKIE_SECURE=true`, HTTPS, and strong random secrets for `IP_HASH_SECRET` and `PURGE_CRON_SECRET`.

---

## Documentation
- [TEST_REPORT.md](TEST_REPORT.md) — automated tests, security/failure tests, accessibility audit, and frozen 40-request + 15-follow-up evaluation results
- [CHANGELOG.md](CHANGELOG.md) — stage-by-stage release history
- [spec.md](spec.md) — build specification and requirements
