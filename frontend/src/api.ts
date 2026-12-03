import type { Health, Job, Report, Submission } from "./types";
export async function request<T>(path: string, init?: RequestInit, timeoutMs = 15000): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      signal: AbortSignal.timeout(timeoutMs),
    });
  } catch {
    throw new Error(
      "Cannot reach the local API. Check the server, then retry. An interrupted submission may still be running; retrying it reuses the same request ID.",
    );
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(
      typeof body.detail === "string"
        ? body.detail
        : `Request failed (${response.status}). Please retry.`,
    );
  }
  return response.json() as Promise<T>;
}
export const api = {
  health: () => request<Health>("/api/health"),
  submit: (payload: Submission) =>
    request<Job>("/api/research", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  status: (id: string) => request<Job>(`/api/research/${id}/status`),
  report: (id: string) => request<Report>(`/api/research/${id}/report`),
  markdown: async (id: string) => {
    const response = await fetch(`/api/research/${id}/report?format=markdown`, {
      signal: AbortSignal.timeout(15000),
    });
    if (!response.ok)
      throw new Error(
        "Report unavailable. Retry or start a new run if the server restarted.",
      );
    return response.text();
  },
};
