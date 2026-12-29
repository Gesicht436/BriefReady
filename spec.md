# BriefReady — Build Specification

A freelancer pastes a client's email or chat. BriefReady labels what is stated, unclear or missing, collects the client's answers through a link, and produces a scope PDF for approval.

**Product rule:** never present an assumption, AI suggestion or freelancer addition as client-confirmed. Unanswered items show **To be confirmed**.

**Build rules for agents:** follow section 10 in order; a stage is done only when its tests pass. Do not build anything in section 11. If something is undefined, ask; do not invent.

## 1. Workflow

**No login anywhere.** No accounts, sign-up, passwords or email collection. Access comes from secrets (section 3A).

1. Freelancer opens the site, creates a project and pastes text (≤10,000 code points). No uploads; client files are listed as text under `Attachments:`. A **Load sample email** button fills synthetic text for demos.
2. On the first project a private workspace is created; the app shows a **recovery link** to save.
3. Analysis shows beside the original. Freelancer corrects it and edits the brief and checklist.
4. AI drafts questions; freelancer edits and approves; app creates a client link that the freelancer copies and sends.
5. Client picks an option, types, or chooses **Not sure**, then submits over HTTPS.
6. Answers appear in that project on the freelancer's dashboard. The client's browser creates an answer PDF to download and email as a copy.
7. Freelancer locks a scope version and downloads the final scope PDF.
8. Approval: client uses an approval link, or freelancer pastes the client's email reply and records the decision.
9. Later messages are pasted and reviewed as changes.

The app sends no email and connects to no mailbox or chat.

## 2. Requirements

| ID | Acceptance condition |
|---|---|
| C1 | One pasted request is analysed |
| C2 | Original stays visible on all screens; selecting a point highlights its phrase |
| C3 | Stated deliverables, features, constraints, dates, responsibilities appear as separate points |
| C4 | Only three statuses: Confirmed, Unclear, Missing |
| C5 | Confirmed and Unclear points quote a stored source |
| C6 | Vague terms are flagged |
| C7 | Relevant unanswered decisions show as Missing |
| C8 | Brief and checklist are editable; generated items are Confirmed inclusions only |
| C9 | Unresolved fields say To be confirmed |
| C10 | Prioritised questions, five first, editable, copyable as text |
| C11 | Brief, questions, checklist support edit, add, remove, copy |
| C12 | No external integration needed beyond the AI API and CAPTCHA |
| C13 | Every feature works with no login or account |

English only. No accounts, pricing, contracts, e-signatures, task management or team workspaces.

## 3. Architecture

```
Browser (React + TypeScript)                Client browser (same app, /c/* routes)
  dashboard and project screens, PDFs           answer and approval pages, PDF rendering
            │ HTTPS, same origin                         │ HTTPS + Bearer link token
            ▼                                            ▼
FastAPI ── api/        routing, schemas, sessions, CSRF, limits
        ── services/   workspaces, projects, analysis, links, scope
        ── domain/     splitter, gate, slots, matcher   (pure: no I/O)
        ── adapters/   llm (openrouter | paid | mock), captcha
        ── db/         repositories, migrations
            │
            ▼
        PostgreSQL (Row-Level Security)
```

One deployable; FastAPI serves the built frontend. Dependencies point inward: `api → services → domain`; `services` call `adapters` and `db`; `domain` imports nothing from them.

| Decision | Reason |
|---|---|
| Model proposes, `domain/gate` decides status | Testable; a model or injected text cannot certify itself |
| One pure gate for request, reply, typed answer and follow-up | One behaviour everywhere |
| Statuses stored, Missing computed | No stale Missing rows |
| Scope versions immutable | Approval always refers to exact content |
| Link stores a frozen copy of approved questions | Later edits cannot change what the client sees |
| PDFs rendered in the browser from server JSON | No server file storage |
| Model behind one adapter | Free-to-paid switch is configuration |

**Transactions** (each atomic): apply a client submission (consume link, store answers, create messages and items); lock a version (check revision, assign sequence); accept a change (record decision, create version).

**Failure handling:** model timeout 15 s including one retry, then rules mode (listed terms, explicit numbers and dates, deliverable type, open decisions, same gate), with a visible notice. Question drafting falls back to a static library. No model call runs inside a database transaction. PDF failure never undoes a submission.

**AI modes (`AI_MODE`):** `prototype` = one pinned free OpenRouter model, synthetic data only, warning acknowledged once, daily call counter. `live` = paid API with no-training terms. Record `model_id` per analysis. No automatic masking.

## 3A. Access without login

| Secret | Held by | Grants | Rules |
|---|---|---|---|
| Session cookie | Freelancer's browser | Its workspace | `__Host-`, HttpOnly, Secure, SameSite=Lax; 30 days, renewed on use |
| Recovery link `/r#<key>` | Freelancer (saved or bookmarked) | Restores the workspace in any browser | Shown once; can be replaced anytime, which revokes the old one |
| Client link `/c#<token>` | Client | One project's questions, or one scope version | No PIN; expires, revocable |

- All secrets are 256-bit random values; only hashes are stored.
- **Mapping:** a client link stores its `project_id`, and a project stores its `workspace_id`. Submission resolves token → project. It does not depend on any freelancer session, so it works when the freelancer is offline and across many open projects.
- The dashboard lists all projects in the workspace with state and expiry date. It refetches on focus and every 30 s while open, and shows “New answers”.
- **Restore:** the page reads the key from the fragment, removes it from the address bar, and posts it to create a new session.
- **Forget this browser** ends the session (for shared computers). Replacing the recovery link can also end all other sessions.
- **Delete workspace** removes all its data.
- A workspace with no freelancer activity or client submission for 30 days is deleted by a daily job.
- Warn the user: anyone with the recovery link controls the workspace; losing both the link and the cookie loses the data.

## 4. Analysis

**Split:** normalise line endings and NFC on the server; split into numbered clauses on line breaks, sentence punctuation and semicolons, keeping decimals and abbreviations; not on commas or “and”. `Attachments:` lines become “Files mentioned (not reviewed)”. The freelancer can exclude clauses that are not from the client.

**Model returns per claim:** `clause_id, quote (exact substring), slot, polarity (INCLUDE|EXCLUDE), asserted, vague`. `asserted=false` or `vague=true` can only lower a status.

**Cue scope:** inside a clause, split into segments at commas, “and”, “or”, “but”. A cue (hedge, condition, negation, vague quantifier) affects:

1. its own segment;
2. following segments that do not start with I, we, it, they, please, also, add, need, want, include, build, make; “but” always stops it;
3. the whole clause, if the clause starts with `if`, `unless`, `depending` or `once`, or the cue stands alone (“…, maybe”).

A quote spanning segments takes the cues of all of them. If the scope is uncertain, mark Unclear.

| Text | Result |
|---|---|
| I need a 5-page site and maybe a blog | site Confirmed; blog Unclear |
| Maybe a blog and a shop | both Unclear |
| We don't need a blog or a shop | both Confirmed exclusions |
| No blog, but add a gallery | blog excluded; gallery Confirmed |
| If budget allows, we want a shop | shop Unclear |

**Gate** (first match wins; show the reason):

| # | Check | Result |
|---|---|---|
| 1 | Quote not in clause | Discard |
| 2 | Quote occurs twice in clause | Unclear |
| 3 | Quoted-reply line (`>`) | Unclear |
| 4 | Question that is not a polite request | Unclear |
| 5 | Non-answer or hedge in scope | Unclear |
| 6 | Condition in scope | Unclear |
| 7 | Negation conflicts with polarity or is ambiguous | Unclear |
| 8 | `competitor`, `old site`, `used to` | Unclear |
| 9 | Detail is in an attachment (“see attached”) | Unclear |
| 10 | Vague descriptor or timing word in quote, or vague quantifier in scope | Unclear |
| 11 | Relative date | Unclear |
| 12 | Conflicts with another client claim | Both Unclear |
| 13 | `asserted=false` or `vague=true` | Unclear |
| 14 | Otherwise | Confirmed |

- Non-answers (“No decision given”): you decide, your choice, up to you, whatever, anything works, as you like, as you think best, don't know, no idea, idk, TBD, will tell later. Checked before negation.
- Descriptors/timing: modern, simple, clean, nice, professional, user-friendly, attractive, basic, quick, quickly, ASAP, soon.
- Quantifiers: some, few, several, etc., like last time.
- Hedges: maybe, might, possibly, perhaps, probably, could, if possible, thinking of, not sure, optional, nice to have, later, eventually.
- Negation: no, not, don't, do not, without, never, no need, instead of, except. An exclusion is Confirmed only as `no X`, `without X`, `don't/do not need X`, `don't/do not include X` (optional article), X = quote, including items that inherit the negation through “and”/“or”.
- “Can/Could/Would you” + build, create, make, design, add, develop, write, set up is a request. Phrase exceptions: “no later than”, “don't forget”, “optional field”.
- Match ignoring case and apostrophe style, on phrase boundaries. A listed term the model misses still creates an Unclear point: timing → `dates`; modern, clean, nice, attractive, professional → `design_direction`; others → `other`.
- Conflict = different values in a single-valued slot (page count, one deadline) or same normalised quote with opposite polarity.
- Coverage: each clause is Used, Vague or Not used; unused clauses can be added manually.
- Empty input is rejected; non-English or non-project text confirms nothing.

**Slots** (deliverable type by keyword; types combine):

| Type | Keywords | Relevant slots besides deliverables, dates, definition_of_done, goal, constraints, responsibilities |
|---|---|---|
| Website | website, site, landing page, web page | features, pages, content_provider, design_direction, hosting_upkeep |
| App | app, application, dashboard, portal | features, content_provider, design_direction, hosting_upkeep |
| Design | logo, poster, flyer, banner, brand identity | content_provider, design_direction |
| Writing / unknown | blog post, article, copywriting / none | none |

`budget` only if mentioned or added; `other` for the rest.

## 5. Brief, questions, links, scope

**Brief order:** confirmed inclusions, exclusions, unclear, To be confirmed, Added by us, checklist, files mentioned. Source evidence is never overwritten. Reword/add creates an “Added by us” entry showing the slot's client status; reject hides and is reversible; move changes slot.

**Checklist:** Confirmed inclusions from deliverables, pages, features. Tick, rename, remove, restore, add.

**Question order:** deliverables, features, pages, content_provider, dates, definition_of_done, goal, constraints, responsibilities, design_direction, hosting_upkeep, budget, other. Missing and Unclear rank equally; one question per slot; quote the client where possible.

**Drafting:** only unresolved slots; 2–4 distinct options; remove duplicates and prices. Always add **Something else** (≤500 chars) and **Not sure**; nothing preselected. Each option is flagged concrete or open (ranges, either/or, vague = open). Freelancer approves every question.

**Answer link:** one project and frozen question set; 30 days, revocable, extendable; one open per project (a new one revokes the old, with warning); URL shown once; one submission; same `Idempotency-Key` and payload returns the same receipt. Page shows project title, questions, storage/AI notice, and that identity is not verified.

| Answer | Result |
|---|---|
| Concrete option | Confirmed; label is the quote; source client link |
| Open option | Unclear |
| Typed text | Each segment becomes a claim in the question's slot and passes the gate; no model call. `no X`/`without X` = exclusion of X; bare “no”/“none” = Unclear; non-answer = Unclear |
| Not sure | Unchanged |
| Contradicts a Confirmed point | Both Unclear until freelancer selects or asks again |

Pasted email replies go through the gate, labelled as pasted by the freelancer. The answer PDF holds title, questions, answers, time and receipt ID; it is never imported as evidence.

**Scope version:** inclusions and exclusions with quotes, checklist, dates, responsibilities, To be confirmed items, a separate “Proposed by the freelancer” section, files mentioned, version ID. The final PDF renders from it. Open items are listed prominently.

**Approval:** link (30 days, one version, approve or request changes, comment ≤2,000) or pasted reply with a manually chosen decision, labelled as recorded by the freelancer. A newer version revokes older unused approval links.

**Changes** (against latest version): `REPEAT` same slot, polarity, normalised quote; `CHANGED` page count or absolute date differs; `REMOVES` explicit exclusion of a locked item; `NEW` slot had nothing; otherwise `REVIEW`. Show old and new quotes. For `REVIEW`, pre-select the locked item with the most shared words; the freelancer confirms. Accept creates a new version (for `REVIEW`, pick item and outcome first); Unclear claims become open questions.

**Sample project:** “View sample” opens a bundled, read-only synthetic project labelled **Sample**. It needs no workspace, AI or CAPTCHA.

**First use:** three-step hint on the empty dashboard; the recovery dialog explains the link in one sentence with Copy and Download-as-text; every wait has a progress state; every error says what to do next.

**UI:** dashboard with state (draft, waiting, new answers, locked, approved), recovery-link and forget-browser controls; workspace with source panel plus Brief, Questions, Checklist, Scope, History; client pages single-column and phone-first. WCAG 2.1 AA; status never by colour alone. Highlight offsets are code points (`Array.from`). PDFs: `@react-pdf/renderer` with an embedded Unicode font.

## 6. Data model

Types: UUID keys, `timestamptz`, child rows `ON DELETE CASCADE` from their parent.

| Table | Columns and constraints |
|---|---|
| workspaces | id, recovery_hash unique, created_at, last_active_at |
| sessions | token_hash pk, workspace_id, csrf_hash, expires_at |
| projects | id, workspace_id, title, revision, updated_at |
| messages | id, project_id, kind (REQUEST, REPLY, LINK_ANSWER, FOLLOWUP, APPROVAL_REPLY), body 1–10,000 chars |
| analyses | id, message_id, mode (model, rules), model_id, rule_version |
| items | id, analysis_id, clause_no, slot, polarity, start_cp, end_cp (>start), status (CONFIRMED, UNCLEAR), reason (required if UNCLEAR), source (CLIENT_MESSAGE, PASTED_REPLY, CLIENT_LINK), superseded_by |
| item_events | id, project_id, item_id?, action (REWORD, REJECT, RESTORE, MOVE, ADD, EXCLUDE_CLAUSE, SELECT_CURRENT), slot, user_text; append-only |
| questions | id, project_id, slot, body, rank, options jsonb, approved, revision |
| checklist_items | id, project_id, item_id?, label, source (CONFIRMED, ADDED_BY_US), ticked, removed, revision |
| scope_versions | id, project_id, sequence, content jsonb; unique(project_id, sequence); updates blocked |
| links | id, token_hash unique, purpose (ANSWER, APPROVE_SCOPE), project_id, scope_version_id (approval only), questions jsonb (answer only), expires_at, revoked_at, consumed_at, idempotency_key, payload_hash, receipt_id; partial unique index: one open ANSWER link per project |
| answers | link_id, question_id, message_id?, kind (OPTION, TEXT, NOT_SURE), option_id; pk(link_id, question_id) |
| approvals | id, scope_version_id, method (LINK, PASTED_REPLY), decision (APPROVED, CHANGES_REQUESTED), comment, message_id? |
| changes | id, base_version_id, item_id, locked_item_id?, outcome, decision (PENDING, ACCEPTED, REJECTED), revision |
| events (workspace_id) / security_audit / rate_limits | no message content |

## 7. API

Freelancer: session cookie; writes need `X-CSRF-Token`. Endpoints marked † also need `X-Captcha-Token`. Client: `Authorization: Bearer <link token>`. Unknown fields are rejected. Errors `{code, message}`: 400, 401, 403, 404, 409 (stale revision), 410 (expired/revoked), 413, 422, 429, 503. Types generated from OpenAPI.

`Analysis = {source_text, mode, model_id, clauses[{id,start,end,coverage}], items[{id,clause_id,slot,polarity,quote,start,end,status,reason,source}], missing[], files_mentioned[]}`
`Question = {id, slot, text, rank, options[{id,label,concrete}], approved, revision}`

| Endpoint | Request → response |
|---|---|
| POST /api/workspace † | → {csrf_token, recovery_url}; sets cookie |
| GET /api/workspace | → {csrf_token, expires_at}; 401 if none |
| POST /api/workspace/restore † | {key} → {csrf_token}; sets cookie |
| POST /api/workspace/recovery-link | {end_other_sessions} → {recovery_url} |
| POST /api/workspace/forget | → 204, clears cookie |
| DELETE /api/workspace | {confirm:true} → 204 |
| GET /api/projects | cursor → {projects[{id,title,state,updated_at}], next_cursor} |
| POST /api/projects † | {title, text} → {id, revision, analysis} |
| GET, DELETE /api/projects/{id} | full project (messages, items, missing, questions, checklist, versions, changes, links, revision) / 204 |
| POST /api/projects/{id}/messages † | {kind: REPLY or FOLLOWUP, text, revision} → {analysis, changes[]} |
| PATCH /api/items/{id} | {action, text?, slot?, revision} → {items, missing, revision} |
| POST /api/projects/{id}/items | {slot, text, revision} → 201 |
| POST /api/projects/{id}/questions/draft † | {revision} → Question[] |
| PATCH /api/questions/{id} | {text?, options?, approved?, revision} → Question |
| POST /api/projects/{id}/checklist-items; PATCH /api/checklist-items/{id} | {label} / {ticked?, label?, removed?, revision} → item |
| POST /api/projects/{id}/answer-links | {question_ids} → {id, url, expires_at} |
| PATCH, DELETE /api/links/{id} | {expires_at} → link / 204 |
| POST /api/projects/{id}/scope-versions | {revision} → {id, sequence, content} |
| POST /api/scope-versions/{id}/approval-links | → {id, url, expires_at} |
| POST /api/scope-versions/{id}/approvals | {reply_text, decision} → 201 |
| PATCH /api/changes/{id} | {decision, outcome?, locked_item_id?, revision} → {change, new_version_id?} |
| GET, POST /api/client/answers | → {project_title, questions, notice} / Idempotency-Key, {answers[{question_id,kind,option_id?,text?}]} → {receipt_id, submitted_at, answers[]} |
| GET, POST /api/client/approval | → {project_title, sequence, content, notice} / Idempotency-Key, {decision, comment?} → {decided_at} |
| GET /api/health | → {status} |

## 8. Security (all mandatory)

**Sessions and authorisation**
- Secrets as in section 3A. Issue a new session on workspace creation and restore; never accept a client-chosen session ID.
- Every query filters by workspace; another workspace's object returns 404.
- RLS with a non-owner role, `FORCE ROW LEVEL SECURITY`, `app.workspace_id` or link scope set by `SET LOCAL`. Lookups by session, recovery or link hash use narrow `SECURITY DEFINER` functions. The purge job has its own role.
- Link token scoped to project, purpose, version and action.

**Requests and browser**
- CSRF token plus Origin check on cookie-authenticated writes; Origin check on workspace create and restore. No CORS.
- `Cache-Control: no-store` on workspace and client responses.
- CSP allows self plus `challenges.cloudflare.com` for scripts and frames; HSTS, nosniff, `Referrer-Policy: no-referrer`, `frame-ancestors 'none'`. All text rendered as text. No analytics or other third-party scripts.
- Pydantic validation, unknown fields forbidden; 64 KB body limit; strip NUL and control characters.
- Parameterised SQL. No server fetch of user-supplied URLs.

**Bot and abuse protection**
- Cloudflare Turnstile, invisible mode, verified server-side, single use. Test keys in CI. If verification is unavailable, refuse the † action with a retry message.

| Limit (429 with `Retry-After`) | Value |
|---|---|
| Workspace creation | 20 per hour per IP |
| Recovery attempts | 10 per 15 min per IP |
| Analysis and drafting | 10 per min, 100 per day per workspace; 300 per day per IP |
| Other freelancer writes | 60 per min per workspace |
| Client view / submit | 30 / 5 per min per IP |

Limits are database-backed, use the trusted proxy IP stored only as a keyed hash, and sit under a global daily model-call cap and provider spend limit.

**AI, secrets, data**
- Pasted and typed text is data, not instructions; no model tools; validate output schema.
- Server-only secrets, secret scanning, pinned lockfiles, dependency audit, least-privilege DB credentials.
- TLS; encryption at rest; backups with one tested restore.
- Never log message text, quotes, answers, bodies, cookies, secrets or Authorization headers, including proxy logs. No stack traces in errors.
- Audit workspace create, restore, recovery replace, deletion, link create/use/revoke, approval.
- Telemetry in PostgreSQL only: analysis_completed, rules_mode_used, point_rejected, questions_drafted, question_edited, link_created, answers_submitted, pdf_failed, scope_locked, scope_decided, change_decided.
- Retention: workspaces 30 days idle; telemetry 90 d; audit 180 d. Deletion removes content and derived rows. Notice states provider, model, storage, deletion date and the CAPTCHA service.

## 9. Tests

- C1–C12 end to end.
- One pass and fail case per gate row. “We don't need a blog” never confirms a blog.
- “Build a modern website quickly”: website Confirmed; modern and quickly Unclear; first five questions = features, pages, content provider, “quickly”, definition of done.
- Several open links update only their own projects; late, expired, revoked and repeated submissions.
- Access: no login screen exists; restore in a second browser; replaced key fails; forget browser; purge at 30 days; answers arrive while the freelancer is offline.
- Security: CAPTCHA missing or reused, CSRF, cross-workspace access, RLS with filters removed, rate limits, XSS, injection, headers, log leakage (marker strings), deletion.
- Model timeout, daily cap, concurrent edits, PDF Unicode, keyboard use.
- ruff, mypy, type hints, PEP 8, strict TypeScript, migration tests, CI on every push.
- Evaluation: ≥40 synthetic requests and 15 follow-ups, unseen set frozen before tuning. Targets: 0 wrong Confirmed; requirement recall ≥85%; p95 <15 s; compare with a plain-prompt baseline.

## 10. Build order

Each stage ends deployed, with tests passing, a tagged commit and a `CHANGELOG.md` entry.

1. **Thin path:** splitter and gate; workspace, session, CSRF, CAPTCHA, rate limits, headers, RLS; paste → analyse → labels and quotes. Deploy.
2. Recovery link, dashboard, editing, checklist, copy, sample project, purge job.
3. Questions, client link, client page, answer PDF.
4. Scope lock, final PDF, both approvals.
5. Change receipts.
6. Evaluation, security and accessibility tests, usability fixes.

## 10A. Required evidence and documents

Record real results only.

- `README.md`: setup, deployed link, architecture diagram, main decisions and reasons.
- `TEST_REPORT.md`: error counts per evaluation run, what failed, what changed; plain-chatbot baseline; security and failure tests (AI down, CAPTCHA down, repeated submission, lost cookie).
- `USABILITY.md`: 3–5 people complete the flow unaided; record where they stopped and the fix.
- `USER_GUIDE.md`, `LIMITATIONS.md`, roadmap (section 11).
- `DISCLOSURES.md`: AI models, libraries, services, templates, AI assistance.
- `CONTRIBUTIONS.md`: what each member actually did.

## 11. Future improvements (do not build now)

| Priority | Improvement | User value | Ready because | Needs first |
|---|---|---|---|---|
| 1 | Hindi and Hinglish analysis | Matches how many clients write | Word lists and model adapter are isolated | Labelled examples per language |
| 2 | Notify freelancer of new answers | No need to keep checking | Submission is one service call | Email provider, consent |
| 3 | Optional PIN on client links | Protects a forwarded link | Links already scoped | Attempt limits |
| 4 | Attachment upload and text extraction | Requirements inside PDFs get analysed | Extracted text can use the same gate | Malware scanning, storage, privacy review |
| 5 | Question bank from past projects | Faster drafting | Questions stored by slot | Enough real projects |
| 6 | QR code to open a workspace on a phone | Easy device switch | Recovery link exists | One-time transfer key |

**Known limits:** English only; word lists can miss phrasing; attachments are not read; links do not verify identity; anyone holding a link can use it; an emailed PDF can be altered.
