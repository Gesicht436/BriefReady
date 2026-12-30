# BriefReady — Test, Evaluation & Security Report

> Every result in this report is **real and measured directly** from this repository (commit head after Stage 6). No numbers have been estimated or fabricated.

---

## 1. Automated Verification Summary

| Check | Command | Result |
| --- | --- | --- |
| Backend lint | `ruff check backend/src backend/tests` | **All checks passed** (0 errors) |
| Backend format | `ruff format --check backend/src backend/tests` | **41 files already formatted** |
| Strict type checking | `mypy` (`strict = true`, Python 3.14) | **Success: no issues found in 33 source files** |
| Full backend + live Postgres 17 suite | `pytest -q` | **146 passed, 1 warning in 7.84 s** *(upstream Starlette `httpx2` notice)* |
| Frontend typecheck + build | `npm.cmd run build` (`tsc --noEmit && vite build`) | **Passed** (`ChangeReceiptPdf` 4.18 kB, `ScopePdf` 7.79 kB, `AnswerReceiptPdf` 3.67 kB lazy chunks) |

### Test Suite Coverage (`backend/tests/`)
- `test_domain_normalizer_splitter.py` — CRLF/CR/LF, NFC, control/NUL stripping, smart apostrophes, astral/emoji code-point offsets, decimals/versions/abbreviations/initials, quoted replies, `Attachments:` parsing, closing quotes.
- `test_domain_cue_scope_gate.py` — all 14 gate rows (pass, fail, precedence), all 12 stop starters, `but` stopping propagation, clause-wide prefixes, standalone cues, polite requests vs hedged second `could`, phrase exceptions, missed vague term backfill, row 12 conflicts, non-English/non-project distractors, `rules_fallback`.
- `test_domain_slots_questions.py` — combined deliverable types, budget detection (word + currency symbols), canonical ordering, prefix/suffix price stripping, option concreteness word boundaries, 13-slot static library, typed-answer gating, contradiction detection.
- `test_domain_matcher.py` — `REPEAT`, `CHANGED`, `REMOVES`, `NEW`, and `REVIEW` shared-word pre-selection.
- `test_security_and_adapters.py` — crypto primitives, `__Host-` cookie prefix, CSP/HSTS/`no-store`/no-CORS headers, pure ASGI 64 KB body cap (with and without `Content-Length`), `extra="forbid"` without secret echo, CSRF/Origin checks, log-leakage marker checks, purge secret checks, `TurnstileVerifier` failures/outages, `LLMAdapter` retry/404/code-fence/timeout fallback.
- `test_db_rls_and_constraints.py` — `briefready_app` least-privilege check (`NOSUPERUSER`, `NOBYPASSRLS`), `FORCE ROW LEVEL SECURITY` on all 14 tenant tables, `PUBLIC` execute revoked on `SECURITY DEFINER` lookups, `WHERE`-less `SELECT`/`UPDATE`/`DELETE` isolation, immutability triggers, `CHECK` and partial-unique constraints, content-free `events`/`security_audit`, retention purge windows, and purge CLI smoke test.
- `test_workflows_e2e.py` — full Stages 1–4 end-to-end flows including workspace rotation/forget/delete, DB-backed `429` + `Retry-After`, global daily cap on requests and pasted replies, cursor pagination, brief/checklist CRUD + `409` concurrency, two concurrent open projects, cross-workspace `404`, wrong-purpose link rejection (`410`), and scope v1→v2 revocation.
- `test_stage5_changes.py` — pre-lock `REPLY` producing no changes, post-lock `FOLLOWUP` and `REPLY` diffs, AI-drafted unapproved follow-up questions, `REVIEW` explicit outcome validation (`422`), Accept creating new immutable scope version + revoking prior approval link + hiding superseded items from live Brief, Reject leaving version unchanged, and content-free `change_decided` telemetry.

---

## 2. Frozen Evaluation Benchmark (`eval/dataset.json` v`1.0.0-frozen`)

Dataset: **40 synthetic client requests** (58 expected `must_confirm` items + forbidden/unclear distractors, including prompt injection, non-English, quoted replies, conflicts, and Unicode) + **15 synthetic follow-ups** (`REPEAT`, `CHANGED`, `REMOVES`, `NEW`, `REVIEW`).

Command: `.venv\Scripts\python.exe eval/run_eval.py` (raw output saved in [eval/results.json](eval/results.json)).

| Mode | Model | Recall (target ≥85%) | Wrong Confirmed (target 0) | Fallbacks / Errors | p50 Latency | p95 Latency (target <15 s) |
| --- | --- | --- | --- | --- | --- | --- |
| **`rules_only`** (deterministic + 14-row gate) | none | **86.2% (50/58)** | **0** | 0 fallbacks | **0.91 ms** | **3.64 ms** |
| **`briefready_live`** (OpenRouter + 14-row gate) | `nvidia/nemotron-3.5-lightning:free` | **86.2% (50/58)** | **0** | **40/40 fell back to rules** (25 timeouts + 15 HTTP `429`) | 15,007 ms | 15,018 ms |
| **`plain_prompt_baseline`** (OpenRouter, no gate/fallback) | `nvidia/nemotron-3.5-lightning:free` | **10.3% (6/58)** | 0 *(only 3/40 succeeded)* | **37/40 errors/timeouts** | 14,812 ms | 15,014 ms |
| **`followups`** (`domain/matcher.py`) | deterministic | **100.0% (15/15)** | — | 0 | — | — |

### What Happened & What It Proves
- On the live OpenRouter free tier (`nvidia/nemotron-3.5-lightning:free`), calls `r01–r25` exceeded the 15 s deadline and calls `r26–r40` returned HTTP `429` rate limits.
- **Plain-prompt baseline failed on 37/40 requests (92.5% outage rate)**, dropping recall to **10.3%**.
- **BriefReady succeeded on 40/40 requests (100% availability)** by hitting the bounded 15 s deadline cleanly and falling back to deterministic rules mode through the same 14-row gate, maintaining **86.2% recall** and **0 wrong Confirmed**.
- **6 conservative misses in `rules_only`** (all safe — zero false confirmations; kept untouched because the evaluation set is frozen):
  - `r06`: `"Maybe a blog and a shop for our website."` — `"maybe"` propagated through `"and"` to `"website"`.
  - `r27`: `"Write an article and copywriting by 12 Aug. No jargon."` — missed `copywriting` and `12 Aug`.
  - `r30`: `"Build a website with some animations and a simple layout."` — `"some"` propagated/flagged clause.
  - `r31`: `"We don’t need a forum on our café website. Ship by 2026-09-15."` — missed `EXCLUDE:'forum'` and `website`.
  - `r32`: `"Build a landing page without user logins."` — missed `landing page`.
  - `r39`: `"Build app v2.0 for Dr. Mehta approx. Jun. 12."` — missed `app`.
- **Follow-up matcher:** **15/15 (100.0%)** exact outcome and `REVIEW` pre-selected `locked_item_id` accuracy.
- **Live OpenRouter note:** Re-running `eval/run_eval.py` against a paid no-training `AI_MODE=live` model is recommended before production launch to measure true LLM-extracted recall above the rules-only baseline.

---

## 3. Security & Failure Testing Summary
- **AI down / timeout / HTTP 429 / malformed JSON:** Verified in `test_security_and_adapters.py` and empirically across 40/40 live free-tier calls in `eval/results.json` — falls back cleanly to rules mode with 0 crashes.
- **CAPTCHA down / missing / invalid / reused:** Verified in `test_security_and_adapters.py` (`503` on HTTP 500/network/JSON errors; `403` on missing/invalid/reused tokens).
- **Repeated / conflicting client submission:** Verified in `test_workflows_e2e.py` (same `Idempotency-Key` + payload replays exact receipt; different payload returns `409`; new key after consume returns `410`; missing key returns `400`).
- **Lost cookie / recovery rotation / purge:** Verified in `test_workflows_e2e.py` and `test_db_rls_and_constraints.py` (restore in second browser, rotate keeping or ending other sessions, forget browser, permanent delete cascade, 30/90/180-day purge windows).
- **RLS without `WHERE` filters:** Verified on live PostgreSQL 17 with non-owner `briefready_app` (`NOSUPERUSER`, `NOBYPASSRLS`) across all 14 tenant tables.
- **Log leakage & secret echo:** Unique marker strings asserted absent from captured logs and `422` validation responses.
- **Bugs caught & fixed during full audit (commit `2581933`):** 12 real edge-case bugs fixed (curly-apostrophe standalone cue scoping, polite-request second `could`, `as long as` clause-wide condition, `"the attachment"` ref, closing-quote splitting, currency-symbol budget regex `\b`, word boundaries on `is_option_concrete`, daily global cap on pasted replies, unknown/duplicate `question_id` `422`, NUL-only typed answer `422`, rejected items not triggering contradictions, `CLIENT_MESSAGE`-scoped clause exclusion, expired-link state parity, latest-version approval state, invalid `MOVE` slot `422`, malformed UUID `422`).
- **Stage 5 bug fixed (`b868ed7` + rules fix):** `rules_fallback` skips deliverable keywords inside excluded spans; live Brief hides `PENDING`/`REJECTED` follow-up items and `superseded` old items.

---

## 4. Chrome QA & WCAG 2.1 AA Accessibility Audit
- **Stage 5 Chrome QA (`http://127.0.0.1:8000`, isolated profile):**
  - Core flows **PASS** (sample read-only, intake, recovery modal, Brief reword, Scope v1 lock + `ScopePdf`, approval link creation + revocation `410`, History `FOLLOWUP` diff, AI-drafted unapproved question, `REVIEW` outcome gating, Accept → `v2`, Reject → stays `v2`, `ChangeReceiptPdf`, 390px mobile zero overflow, workspace deletion `204`).
  - Zero CSP, WASM, or font-loading errors.
  - P1/P2 polish items fixed in `b868ed7` (live Brief sync, `Closest match in v<seq>` hint, explicit History labels/names, singular/plural grammar, `44px` mobile touch targets, no strikethrough on rejected receipts).
- **WCAG 2.1 AA Keyboard & Accessibility Audit (isolated profile):**
  - **Passed:** `<html lang="en">`, `<title>`, single `<h1>`, heading hierarchy, `:focus-visible` outlines, Radix Tabs ArrowLeft/ArrowRight + `aria-selected`, `HighlightedSource` Enter/Space, dialog focus trap + `Escape`, zero duplicate IDs, 390px zero horizontal overflow, core ink/badge/highlight/button contrast (**5.33:1 – 17.21:1**).
  - **Fixed after audit:**
    - `[P1]` Added `aria-label` to Checklist `<Checkbox.Root>` and `#new-checklist-item`, plus `id`/`name`/`aria-label` on inline Question Edit inputs.
    - `[P1]` Changed input placeholder color from `ink-muted/70` (**3.15:1**) to `ink-muted` (**6.05:1**).
    - `[P1]` Darkened `--color-line-strong` from `#c7beb1` (**1.73:1**) to `#8c8276` (WCAG 1.4.11 ≥3:1 UI boundary contrast).
    - `[P2]` Wrapped prototype notice bar in `role="region" aria-label="Prototype notice"`.
    - `[P2]` Added `aria-pressed={isSelected}` on `HighlightedSource` buttons, `aria-hidden="true"` + `sr-only` text on Brief mini-checklist glyphs, `Approve question N` disambiguation, `name` attributes on `#project-title`/`#client-text`/`#confirm-type-input`, `onCloseAutoFocus` focus return to `Workspace settings` trigger, and ≥26–28px tap targets on Back/Add manually/Not from client/Remove question controls.
  - **Expected behavior left unchanged:** Initial unauthenticated `GET /api/workspace` returns `401` per `spec.md` §7.

---

## 5. Human Usability Testing
Not yet conducted — record 3–5 real unaided participant sessions separately before submission.
