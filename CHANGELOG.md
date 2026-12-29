# Changelog

All notable changes to BriefReady are recorded here by build stage.

## Unreleased — Stage 1 (Thin Path)
- Configured Python 3.14 project (`pyproject.toml`), removed unused data-science dependencies, added Docker Compose Postgres, multi-stage `Dockerfile`, `vercel.json`, and GitHub Actions CI.
- Added Alembic baseline migration with full `spec.md` §6 schema, immutable `scope_versions` trigger, partial unique index for one open `ANSWER` link per project, `FORCE ROW LEVEL SECURITY`, non-owner `briefready_app` and `briefready_purge` roles, and narrow `SECURITY DEFINER` hash-lookup functions.
- Implemented pure `domain/` package: Unicode NFC + line-ending normalizer, clause splitter, `Attachments:` extractor, cue-scope parser, 14-row deterministic evidence gate, slot detection, conflict detection, and rules-mode fallback.
- Implemented `adapters/` (`mock`, `openrouter`, `paid` LLM adapter with 15 s timeout + 1 retry; Cloudflare Turnstile verifier) and security-hardened FastAPI backend (256-bit hashed secrets, `__Host-` session cookies, CSRF + Origin checks, strict CSP headers, DB-backed keyed-IP rate limits, zero sensitive logging).
- Built Stage 1 Vite + React + TypeScript + Tailwind v4 + Radix UI frontend with warm off-white editorial palette, self-hosted `Source Serif 4` / `Inter` / `IBM Plex Mono`, multi-template sample email loader, side-by-side Unicode-code-point source highlighting, and gate reasons.
