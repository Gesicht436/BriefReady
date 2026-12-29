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

export interface ProjectDetail {
  id: string;
  title: string;
  revision: number;
  updated_at: string;
  state: string;
  analysis: Analysis;
  checklist_items: ChecklistItem[];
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
  const timeoutId = setTimeout(() => controller.abort(), 30_000);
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
};
