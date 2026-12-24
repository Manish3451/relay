// The one way the UI talks to the API.
//
//   request("GET", "/v1/agents") ─► fetch with  Authorization: Bearer <Supabase token>   (none in dev auth)
//                                               X-Org-Id: <the org picked in the rail>
//                               ◄─ JSON, or an ApiError built from {"error": {"code", "message", "fields"}}
//
// The auth and org providers plug themselves in with configureClient(); nothing else reads tokens.

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fields: Record<string, string>;

  constructor(status: number, code: string, message: string, fields: Record<string, string> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

type Hooks = { getToken: () => Promise<string | null>; getOrgId: () => string | null; onUnauthorized: () => void };
let hooks: Hooks = { getToken: async () => null, getOrgId: () => null, onUnauthorized: () => {} };

export function configureClient(next: Partial<Hooks>): void {
  hooks = { ...hooks, ...next };
}

export async function authToken(): Promise<string | null> {
  return hooks.getToken();
}

export function currentOrgId(): string | null {
  return hooks.getOrgId();
}

export type Query = Record<string, string | number | boolean | null | undefined>;

export function withQuery(path: string, query?: Query): string {
  if (!query) return path;
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) {
    if (v !== undefined && v !== null && v !== "") params.set(k, String(v));
  }
  const qs = params.toString();
  return qs ? `${path}?${qs}` : path;
}

export async function request<T>(method: string, path: string, opts: { body?: unknown; query?: Query } = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const token = await hooks.getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  const org = hooks.getOrgId();
  if (org) headers["X-Org-Id"] = org;
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";

  let res: Response;
  try {
    res = await fetch(withQuery(path, opts.query), {
      method,
      headers,
      body: opts.body === undefined ? undefined : JSON.stringify(opts.body),
    });
  } catch {
    throw new ApiError(0, "network", "Could not reach the Relay server. Check your connection and try again.");
  }

  if (res.status === 204) return undefined as T;
  const text = await res.text();
  const data: unknown = text ? safeJson(text) : undefined;
  if (!res.ok) {
    if (res.status === 401) hooks.onUnauthorized();
    throw toApiError(res.status, data);
  }
  return data as T;
}

function safeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

function toApiError(status: number, data: unknown): ApiError {
  if (data && typeof data === "object" && "error" in data) {
    const e = (data as { error: { code?: string; message?: string; fields?: Record<string, string> } }).error;
    return new ApiError(status, e.code ?? "error", e.message ?? `Request failed (${status})`, e.fields ?? {});
  }
  if (data && typeof data === "object" && "detail" in data) {
    const d = (data as { detail: unknown }).detail;
    return new ApiError(status, "error", typeof d === "string" ? d : `Request failed (${status})`);
  }
  return new ApiError(status, "error", `Request failed (${status})`);
}

export const api = {
  get: <T>(path: string, query?: Query) => request<T>("GET", path, { query }),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, { body: body ?? {} }),
  put: <T>(path: string, body: unknown) => request<T>("PUT", path, { body }),
  patch: <T>(path: string, body: unknown) => request<T>("PATCH", path, { body }),
  del: <T = void>(path: string) => request<T>("DELETE", path),
};
