import type {
  Brief,
  ClientCardsResponse,
  CreateBriefResponse,
  UpdateBriefPayload,
} from "../../../contracts/types";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body.detail) message = body.detail;
    } catch {
      // The response may not contain JSON.
    }
    throw new Error(message);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export function createBrief(text: string): Promise<CreateBriefResponse> {
  return request("/api/briefs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });
}

export function getBrief(id: string, ownerToken: string): Promise<Brief> {
  return request(`/api/briefs/${encodeURIComponent(id)}`, {
    headers: { "X-Owner-Token": ownerToken },
  });
}

export function updateBrief(
  id: string,
  ownerToken: string,
  payload: UpdateBriefPayload,
): Promise<Brief> {
  return request(`/api/briefs/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
      "X-Owner-Token": ownerToken,
    },
    body: JSON.stringify(payload),
  });
}

export async function shareBrief(id: string, ownerToken: string): Promise<string> {
  const result = await request<{ client_token: string }>(
    `/api/briefs/${encodeURIComponent(id)}/share`,
    { method: "POST", headers: { "X-Owner-Token": ownerToken } },
  );
  return `${window.location.origin}/#client=${encodeURIComponent(result.client_token)}`;
}

export function getClientCards(clientToken: string): Promise<ClientCardsResponse> {
  return request("/api/answer", {
    headers: { "X-Client-Token": clientToken },
  });
}

export function submitClientAnswers(
  clientToken: string,
  choices: Record<string, string>,
): Promise<void> {
  return request<void>("/api/answer", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Client-Token": clientToken,
    },
    body: JSON.stringify({ choices }),
  });
}
