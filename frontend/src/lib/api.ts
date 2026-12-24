export class ApiError extends Error {
  constructor(public status: number, message: string, public headers: Headers) {
    super(message);
  }
}

let csrf = "";
export const setCsrf = (t: string) => {
  csrf = t;
};

function detail(body: unknown, status: number): string {
  const d = (body as { detail?: unknown })?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((e: { msg?: string; loc?: unknown[] }) => `${(e.loc ?? []).slice(1).join(".")}: ${e.msg}`).join("; ");
  return `Fehler ${status}`;
}

export async function api<T = any>(path: string, opts: { method?: string; body?: unknown; form?: FormData; params?: Record<string, string | number> } = {}): Promise<T> {
  const method = opts.method ?? (opts.body || opts.form ? "POST" : "GET");
  const url = new URL("/api" + path, window.location.origin);
  Object.entries(opts.params ?? {}).forEach(([k, v]) => url.searchParams.set(k, String(v)));
  const headers: Record<string, string> = {};
  if (method !== "GET") headers["X-CSRF-Token"] = csrf;
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  let res: Response;
  try {
    res = await fetch(url, { method, headers, body, credentials: "same-origin" });
  } catch {
    throw new ApiError(0, "Panel-Backend nicht erreichbar.", new Headers());
  }
  const ct = res.headers.get("content-type") ?? "";
  const data = ct.includes("json") ? await res.json() : await res.text();
  if (!res.ok) {
    if (res.status === 401 && path !== "/auth/login") window.dispatchEvent(new Event("rwp-unauthorized"));
    throw new ApiError(res.status, detail(data, res.status), res.headers);
  }
  return data as T;
}

export const apiUrl = (path: string, params: Record<string, string | number> = {}) => {
  const u = new URL("/api" + path, window.location.origin);
  Object.entries(params).forEach(([k, v]) => u.searchParams.set(k, String(v)));
  return u.pathname + u.search;
};

export interface Job {
  id: string;
  kind: string;
  title: string;
  status: "queued" | "running" | "done" | "failed";
  progress: number | null;
  log: string[];
  error: string | null;
  result: Record<string, unknown> | null;
}

export type Role = "observer" | "moderator" | "admin" | "owner";
export const ROLE_RANK: Record<Role, number> = { observer: 0, moderator: 1, admin: 2, owner: 3 };
export const hasRole = (role: Role | undefined, min: Role) => !!role && ROLE_RANK[role] >= ROLE_RANK[min];
