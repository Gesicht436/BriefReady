export interface Clause {
  id: number;
  start: number;
  end: number;
  coverage: 'USED' | 'VAGUE' | 'NOT_USED';
  is_quoted_reply: boolean;
  excluded?: boolean;
}

export interface GatedItem {
  id: string;
  clause_id: number;
  slot: string;
  polarity: 'INCLUDE' | 'EXCLUDE';
  quote: string;
  start: number;
  end: number;
  status: 'CONFIRMED' | 'UNCLEAR';
  reason: string | null;
  source: 'CLIENT_MESSAGE' | 'PASTED_REPLY' | 'CLIENT_LINK';
  rejected?: boolean;
  reworded_text?: string | null;
  clause_excluded?: boolean;
}

export interface AddedItem {
  id: string;
  slot: string;
  text: string;
  created_at: string;
}

export interface ChecklistItem {
  id: string;
  item_id: string | null;
  label: string;
  source: 'CONFIRMED' | 'ADDED_BY_US';
  ticked: boolean;
  removed: boolean;
  revision: number;
}

export interface QuestionOption {
  id: string;
  label: string;
  concrete: boolean;
  visual_key?: string | null;
}

export interface Question {
  id: string;
  slot: string;
  text: string;
  rank: number;
  options: QuestionOption[];
  approved: boolean;
  revision: number;
}

export interface LinkSummary {
  id: string;
  purpose: string;
  expires_at: string;
  revoked_at: string | null;
  consumed_at: string | null;
  receipt_id: string | null;
  created_at: string;
}

export interface MessageSummary {
  id: string;
  kind: string;
  body: string;
  created_at: string;
}

export interface ScopeContent {
  version_id: string;
  sequence: number;
  locked_at: string;
  project_title: string;
  rule_version: string;
  confirmed_inclusions: Array<{
    id: string;
    slot: string;
    quote: string;
    source: string;
    reworded_text?: string | null;
  }>;
  confirmed_exclusions: Array<{
    id: string;
    slot: string;
    quote: string;
    source: string;
  }>;
  unclear_items: Array<{
    id: string;
    slot: string;
    quote: string;
    reason: string;
    source: string;
  }>;
  to_be_confirmed: string[];
  proposed_by_freelancer: AddedItem[];
  dates: Array<{
    quote: string;
    status: string;
    reason?: string | null;
    source: string;
  }>;
  responsibilities: Array<{
    quote: string;
    status: string;
    reason?: string | null;
    source: string;
  }>;
  checklist: Array<{
    label: string;
    source: string;
    ticked: boolean;
  }>;
  files_mentioned: string[];
}

export interface ApprovalSummary {
  id: string;
  method: 'LINK' | 'PASTED_REPLY';
  decision: 'APPROVED' | 'CHANGES_REQUESTED';
  comment: string | null;
  created_at: string;
}

export interface ScopeVersion {
  id: string;
  sequence: number;
  content: ScopeContent;
  created_at: string;
  approvals: ApprovalSummary[];
  open_approval_link: { id: string; expires_at: string } | null;
}

export interface ClientApprovalView {
  project_title: string;
  sequence: number;
  content: ScopeContent;
  expires_at: string;
  notice: string;
}

export interface SubmitClientApprovalResponse {
  decided_at: string;
  decision: 'APPROVED' | 'CHANGES_REQUESTED';
  comment: string | null;
}

export interface Analysis {
  source_text: string;
  mode: 'model' | 'rules';
  model_id: string;
  rule_version: string;
  clauses: Clause[];
  items: GatedItem[];
  added_items: AddedItem[];
  missing: string[];
  files_mentioned: string[];
}

export interface PublicConfig {
  ai_mode: string;
  model_id: string;
  turnstile_enabled: boolean;
  turnstile_site_key: string;
  max_input_chars: number;
}

export interface WorkspaceCreateResponse {
  csrf_token: string;
  recovery_url: string;
  expires_at: string;
}

export interface WorkspaceInfoResponse {
  csrf_token: string;
  expires_at: string;
  ai_mode: string;
  model_id: string;
}

export interface ProjectSummary {
  id: string;
  title: string;
  state: 'draft' | 'waiting' | 'new_answers' | 'locked' | 'approved' | string;
  updated_at: string;
  expires_at: string | null;
  has_new_answers: boolean;
}

export interface LockedCandidate {
  id: string;
  slot: string;
  polarity: 'INCLUDE' | 'EXCLUDE';
  quote: string;
}

export interface ChangeReceipt {
  id: string;
  base_version_id: string;
  base_version_sequence: number;
  item_id: string;
  locked_item_id: string | null;
  old_quote: string | null;
  new_quote: string;
  slot: string;
  polarity: 'INCLUDE' | 'EXCLUDE';
  status: 'CONFIRMED' | 'UNCLEAR';
  source: string;
  outcome: 'REPEAT' | 'CHANGED' | 'REMOVES' | 'NEW' | 'REVIEW';
  decision: 'PENDING' | 'ACCEPTED' | 'REJECTED';
  revision: number;
  created_at: string;
  locked_candidates: LockedCandidate[];
}

export interface ProjectDetail {
  id: string;
  title: string;
  revision: number;
  updated_at: string;
  state: string;
  analysis: Analysis;
  checklist_items: ChecklistItem[];
  questions: Question[];
  links: LinkSummary[];
  messages: MessageSummary[];
  scope_versions: ScopeVersion[];
  changes: ChangeReceipt[];
}

export interface ClientAnswersView {
  project_title: string;
  expires_at: string;
  questions: Array<{
    id: string;
    slot: string;
    text: string;
    rank: number;
    options: QuestionOption[];
  }>;
  notice: string;
}

export interface ReceiptAnswerItem {
  question_id: string;
  question: string;
  kind: string;
  answer: string;
}

export interface SubmitClientAnswersResponse {
  receipt_id: string;
  submitted_at: string;
  project_title: string;
  answers: ReceiptAnswerItem[];
}

export interface ApiErrorPayload {
  code: string;
  message: string;
}

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 45_000);
  let res: Response;
  try {
    res = await fetch(url, {
      credentials: 'same-origin',
      signal: controller.signal,
      ...init,
      headers: {
        'Content-Type': 'application/json',
        ...(init?.headers ?? {}),
      },
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new ApiError(504, 'request_timeout', 'The request timed out. Please retry.');
    }
    throw err;
  } finally {
    clearTimeout(timeoutId);
  }
  if (!res.ok) {
    let code = 'error';
    let message = `Request failed (${res.status}). Please retry.`;
    try {
      const body = (await res.json()) as Partial<ApiErrorPayload>;
      if (body.code) code = body.code;
      if (body.message) message = body.message;
    } catch {
      // Keep fallback message
    }
    throw new ApiError(res.status, code, message);
  }
  return (await res.json()) as T;
}

async function requestVoid(url: string, init?: RequestInit): Promise<void> {
  const res = await fetch(url, {
    credentials: 'same-origin',
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers ?? {}),
    },
  });
  if (!res.ok && res.status !== 204) {
    let code = 'error';
    let message = `Request failed (${res.status}). Please retry.`;
    try {
      const body = (await res.json()) as Partial<ApiErrorPayload>;
      if (body.code) code = body.code;
      if (body.message) message = body.message;
    } catch {
      // Keep fallback
    }
    throw new ApiError(res.status, code, message);
  }
}

export const api = {
  getConfig: () => requestJson<PublicConfig>('/api/config'),
  getWorkspace: () => requestJson<WorkspaceInfoResponse>('/api/workspace'),
  createWorkspace: (captchaToken: string) =>
    requestJson<WorkspaceCreateResponse>('/api/workspace', {
      method: 'POST',
      headers: { 'X-Captcha-Token': captchaToken },
    }),
  restoreWorkspace: (key: string, captchaToken: string) =>
    requestJson<{ csrf_token: string; expires_at: string }>('/api/workspace/restore', {
      method: 'POST',
      headers: { 'X-Captcha-Token': captchaToken },
      body: JSON.stringify({ key }),
    }),
  rotateRecoveryLink: (csrfToken: string, endOtherSessions: boolean) =>
    requestJson<{ recovery_url: string }>('/api/workspace/recovery-link', {
      method: 'POST',
      headers: { 'X-CSRF-Token': csrfToken },
      body: JSON.stringify({ end_other_sessions: endOtherSessions }),
    }),
  forgetBrowser: (csrfToken: string) =>
    requestVoid('/api/workspace/forget', {
      method: 'POST',
      headers: { 'X-CSRF-Token': csrfToken },
    }),
  deleteWorkspace: (csrfToken: string) =>
    requestVoid('/api/workspace', {
      method: 'DELETE',
      headers: { 'X-CSRF-Token': csrfToken },
      body: JSON.stringify({ confirm: true }),
    }),
  listProjects: (cursor?: string | null) =>
    requestJson<{ projects: ProjectSummary[]; next_cursor: string | null }>(
      cursor ? `/api/projects?cursor=${encodeURIComponent(cursor)}` : '/api/projects',
    ),
  createProject: (title: string, text: string, csrfToken: string, captchaToken: string) =>
    requestJson<ProjectDetail>('/api/projects', {
      method: 'POST',
      headers: {
        'X-CSRF-Token': csrfToken,
        'X-Captcha-Token': captchaToken,
      },
      body: JSON.stringify({ title, text }),
    }),
  getProject: (id: string) => requestJson<ProjectDetail>(`/api/projects/${id}`),
  deleteProject: (id: string, csrfToken: string) =>
    requestVoid(`/api/projects/${id}`, {
      method: 'DELETE',
      headers: { 'X-CSRF-Token': csrfToken },
    }),
  patchItem: (
    itemId: string,
    csrfToken: string,
    body: {
      action: 'REWORD' | 'REJECT' | 'RESTORE' | 'MOVE' | 'SELECT_CURRENT';
      text?: string;
      slot?: string;
      revision: number;
    },
  ) =>
    requestJson<ProjectDetail>(`/api/items/${itemId}`, {
      method: 'PATCH',
      headers: { 'X-CSRF-Token': csrfToken },
      body: JSON.stringify(body),
    }),
  addManualItem: (
    projectId: string,
    csrfToken: string,
    body: { slot: string; text: string; revision: number },
  ) =>
    requestJson<ProjectDetail>(`/api/projects/${projectId}/items`, {
      method: 'POST',
      headers: { 'X-CSRF-Token': csrfToken },
      body: JSON.stringify(body),
    }),
  excludeClause: (
    projectId: string,
    clauseNo: number,
    csrfToken: string,
    body: { excluded: boolean; revision: number },
  ) =>
    requestJson<ProjectDetail>(`/api/projects/${projectId}/clauses/${clauseNo}/exclude`, {
      method: 'POST',
      headers: { 'X-CSRF-Token': csrfToken },
      body: JSON.stringify(body),
    }),
  createChecklistItem: (projectId: string, csrfToken: string, label: string) =>
    requestJson<ChecklistItem>(`/api/projects/${projectId}/checklist-items`, {
      method: 'POST',
      headers: { 'X-CSRF-Token': csrfToken },
      body: JSON.stringify({ label }),
    }),
  patchChecklistItem: (
    checklistId: string,
    csrfToken: string,
    body: { ticked?: boolean; label?: string; removed?: boolean; revision: number },
  ) =>
    requestJson<ChecklistItem>(`/api/checklist-items/${checklistId}`, {
      method: 'PATCH',
      headers: { 'X-CSRF-Token': csrfToken },
      body: JSON.stringify(body),
    }),
  draftQuestions: (projectId: string, csrfToken: string, captchaToken: string, revision: number) =>
    requestJson<Question[]>(`/api/projects/${projectId}/questions/draft`, {
      method: 'POST',
      headers: { 'X-CSRF-Token': csrfToken, 'X-Captcha-Token': captchaToken },
      body: JSON.stringify({ revision }),
    }),
  createQuestion: (
    projectId: string,
    csrfToken: string,
    body: { slot: string; text: string; options: Array<{ label: string }> },
  ) =>
    requestJson<Question>(`/api/projects/${projectId}/questions`, {
      method: 'POST',
      headers: { 'X-CSRF-Token': csrfToken },
      body: JSON.stringify(body),
    }),
  patchQuestion: (
    questionId: string,
    csrfToken: string,
    body: {
      text?: string;
      options?: Array<{ id?: string; label: string; visual_key?: string | null }>;
      approved?: boolean;
      revision: number;
    },
  ) =>
    requestJson<Question>(`/api/questions/${questionId}`, {
      method: 'PATCH',
      headers: { 'X-CSRF-Token': csrfToken },
      body: JSON.stringify(body),
    }),
  deleteQuestion: (questionId: string, csrfToken: string) =>
    requestVoid(`/api/questions/${questionId}`, {
      method: 'DELETE',
      headers: { 'X-CSRF-Token': csrfToken },
    }),
  createAnswerLink: (projectId: string, csrfToken: string) =>
    requestJson<{ id: string; url: string; expires_at: string; question_count: number }>(
      `/api/projects/${projectId}/answer-links`,
      {
        method: 'POST',
        headers: { 'X-CSRF-Token': csrfToken },
        body: JSON.stringify({}),
      },
    ),
  extendLink: (linkId: string, csrfToken: string, expiresAtIso: string) =>
    requestJson<LinkSummary>(`/api/links/${linkId}`, {
      method: 'PATCH',
      headers: { 'X-CSRF-Token': csrfToken },
      body: JSON.stringify({ expires_at: expiresAtIso }),
    }),
  revokeLink: (linkId: string, csrfToken: string) =>
    requestVoid(`/api/links/${linkId}`, {
      method: 'DELETE',
      headers: { 'X-CSRF-Token': csrfToken },
    }),
  postReplyMessage: (
    projectId: string,
    csrfToken: string,
    captchaToken: string,
    text: string,
    revision: number,
    kind: 'REPLY' | 'FOLLOWUP' = 'REPLY',
  ) =>
    requestJson<ProjectDetail>(`/api/projects/${projectId}/messages`, {
      method: 'POST',
      headers: { 'X-CSRF-Token': csrfToken, 'X-Captcha-Token': captchaToken },
      body: JSON.stringify({ kind, text, revision }),
    }),
  patchChange: (
    changeId: string,
    csrfToken: string,
    body: {
      decision: 'ACCEPTED' | 'REJECTED';
      outcome?: 'REPEAT' | 'CHANGED' | 'REMOVES' | 'NEW' | 'REVIEW';
      locked_item_id?: string | null;
      revision: number;
    },
  ) =>
    requestJson<{ change: ChangeReceipt; new_version_id: string | null }>(
      `/api/changes/${changeId}`,
      {
        method: 'PATCH',
        headers: { 'X-CSRF-Token': csrfToken },
        body: JSON.stringify(body),
      },
    ),
  clientGetAnswers: (linkToken: string) =>
    requestJson<ClientAnswersView>('/api/client/answers', {
      headers: { Authorization: `Bearer ${linkToken}` },
    }),
  clientSubmitAnswers: (
    linkToken: string,
    idempotencyKey: string,
    answers: Array<{
      question_id: string;
      kind: 'OPTION' | 'TEXT' | 'NOT_SURE';
      option_id?: string;
      text?: string;
    }>,
  ) =>
    requestJson<SubmitClientAnswersResponse>('/api/client/answers', {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${linkToken}`,
        'Idempotency-Key': idempotencyKey,
      },
      body: JSON.stringify({ answers }),
    }),
  lockScopeVersion: (projectId: string, csrfToken: string, revision: number) =>
    requestJson<ScopeVersion>(`/api/projects/${projectId}/scope-versions`, {
      method: 'POST',
      headers: { 'X-CSRF-Token': csrfToken },
      body: JSON.stringify({ revision }),
    }),
  createApprovalLink: (versionId: string, csrfToken: string) =>
    requestJson<{ id: string; url: string; expires_at: string }>(
      `/api/scope-versions/${versionId}/approval-links`,
      {
        method: 'POST',
        headers: { 'X-CSRF-Token': csrfToken },
      },
    ),
  recordPastedApproval: (
    versionId: string,
    csrfToken: string,
    replyText: string,
    decision: 'APPROVED' | 'CHANGES_REQUESTED',
  ) =>
    requestJson<ApprovalSummary>(`/api/scope-versions/${versionId}/approvals`, {
      method: 'POST',
      headers: { 'X-CSRF-Token': csrfToken },
      body: JSON.stringify({ reply_text: replyText, decision }),
    }),
  clientGetLinkPurpose: (linkToken: string) =>
    requestJson<{ purpose: 'ANSWER' | 'APPROVE_SCOPE' }>('/api/client/link', {
      headers: { Authorization: `Bearer ${linkToken}` },
    }),
  clientGetApproval: (linkToken: string) =>
    requestJson<ClientApprovalView>('/api/client/approval', {
      headers: { Authorization: `Bearer ${linkToken}` },
    }),
  clientSubmitApproval: (
    linkToken: string,
    idempotencyKey: string,
    decision: 'APPROVED' | 'CHANGES_REQUESTED',
    comment?: string,
  ) =>
    requestJson<SubmitClientApprovalResponse>('/api/client/approval', {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${linkToken}`,
        'Idempotency-Key': idempotencyKey,
      },
      body: JSON.stringify({ decision, comment: comment || null }),
    }),
};
