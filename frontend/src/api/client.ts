export interface Clause {
  id: number;
  start: number;
  end: number;
  coverage: 'USED' | 'VAGUE' | 'NOT_USED';
  is_quoted_reply: boolean;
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
}

export interface Analysis {
  source_text: string;
  mode: 'model' | 'rules';
  model_id: string;
  rule_version: string;
  clauses: Clause[];
  items: GatedItem[];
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
  state: string;
  updated_at: string;
}

export interface ProjectDetail {
  id: string;
  title: string;
  revision: number;
  updated_at: string;
  state: string;
  analysis: Analysis;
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

export const api = {
  getConfig: () => requestJson<PublicConfig>('/api/config'),
  getWorkspace: () => requestJson<WorkspaceInfoResponse>('/api/workspace'),
  createWorkspace: (captchaToken: string) =>
    requestJson<WorkspaceCreateResponse>('/api/workspace', {
      method: 'POST',
      headers: { 'X-Captcha-Token': captchaToken },
    }),
  listProjects: () => requestJson<{ projects: ProjectSummary[]; next_cursor: string | null }>('/api/projects'),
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
  deleteProject: async (id: string, csrfToken: string) => {
    const res = await fetch(`/api/projects/${id}`, {
      method: 'DELETE',
      credentials: 'same-origin',
      headers: { 'X-CSRF-Token': csrfToken },
    });
    if (!res.ok && res.status !== 204) {
      throw new ApiError(res.status, 'delete_failed', 'Could not delete project. Please retry.');
    }
  },
};
