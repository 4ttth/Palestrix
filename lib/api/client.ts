/*
 * The frontend's single doorway to the core API (Phase 5).
 *
 * Base URL: NEXT_PUBLIC_PALESTRIX_API (an origin, no trailing slash),
 * defaulting to the development API at http://localhost:8000. Paths are
 * given in full ("/api/v1/...") so they read exactly like docs/public-api.md
 * and the plugin ScopedApi contract.
 *
 * Auth: the session bearer token lives in localStorage and rides in the
 * Authorization header — never in cookies, so CSRF has nothing to ride on.
 */

import { DEMO, demoRequest, isDemoError } from "@/lib/demo/api";

export const API_ORIGIN =
  process.env.NEXT_PUBLIC_PALESTRIX_API ?? "http://localhost:8000";

export type ApiPath = `/api/v1/${string}` | "/healthz";

const TOKEN_KEY = "palestrix.token";

export function readToken(): string | null {
  if (typeof window === "undefined") return null;
  // Demo build: the first visit starts signed in; signing out still works.
  if (DEMO && !window.localStorage.getItem("palestrix.demo.started")) {
    window.localStorage.setItem("palestrix.demo.started", "1");
    window.localStorage.setItem(TOKEN_KEY, "demo-session");
  }
  return window.localStorage.getItem(TOKEN_KEY);
}

export function writeToken(token: string) {
  window.localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken() {
  window.localStorage.removeItem(TOKEN_KEY);
}

/** Structured API failure. `detail` keeps the backend's shape: a string for
 * plain errors, an object for machine-readable ones (quota_exceeded,
 * insufficient_palestras, cooldown). */
export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(status: number, detail: unknown) {
    super(typeof detail === "string" ? detail : apiErrorLabel(status, detail));
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }

  /** The backend's error code when the detail is structured, else null. */
  get code(): string | null {
    if (
      this.detail &&
      typeof this.detail === "object" &&
      "error" in this.detail
    ) {
      return String((this.detail as { error: unknown }).error);
    }
    return null;
  }
}

function apiErrorLabel(status: number, detail: unknown): string {
  const code =
    detail && typeof detail === "object" && "error" in detail
      ? String((detail as { error: unknown }).error)
      : null;
  switch (code) {
    case "quota_exceeded": {
      const d = detail as {
        quota?: string;
        limit?: number;
        used?: number;
        requested?: number;
      };
      if (d.quota === "host_memory") {
        return `The lab server is full right now (${d.used ?? "?"} of ${d.limit ?? "?"} GB in use). Try again when another lab ends.`;
      }
      const noun =
        d.quota === "cpu" ? "vCPU" : d.quota === "ram" ? "RAM (GB)" : "instance";
      const numbers =
        d.limit !== undefined && d.used !== undefined && d.requested !== undefined
          ? ` (${d.used} in use + ${d.requested} requested > ${d.limit})`
          : "";
      return `Your tenant is at its ${noun} quota${numbers}. Destroy an instance first, or ask an administrator to raise the cap.`;
    }
    case "insufficient_palestras": {
      const d = detail as { cost?: number; balance?: number };
      return `Not enough Palestras: costs ${d.cost ?? "?"} P, you have ${d.balance ?? "?"} P.`;
    }
    case "cooldown": {
      const d = detail as { retry_after?: number };
      return `Cooldown active. Try again in ${d.retry_after ?? "a few"} seconds.`;
    }
    default:
      return `Request failed (${status}).`;
  }
}

async function request<T>(
  path: ApiPath,
  init: RequestInit = {}
): Promise<T> {
  if (DEMO) {
    try {
      return await demoRequest<T>(init.method ?? "GET", path, init.body);
    } catch (err) {
      if (isDemoError(err)) throw new ApiError(err.status, err.detail);
      throw err;
    }
  }
  const headers = new Headers(init.headers);
  const token = readToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && typeof init.body === "string") {
    headers.set("Content-Type", "application/json");
  }
  let resp: Response;
  try {
    resp = await fetch(`${API_ORIGIN}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, "The API is unreachable. Is the backend running?");
  }
  if (!resp.ok) {
    let detail: unknown = resp.statusText;
    try {
      const body = await resp.json();
      detail = body?.detail ?? body;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(resp.status, detail);
  }
  if (resp.status === 204) return undefined as T;
  return (await resp.json()) as T;
}

const instanceListeners = new Set<() => void>();

/** Calls back after this tab launches, stops, extends or destroys a lab, from
 * any screen. For what outlives a page, such as the sidebar's count. */
export function onInstancesChanged(listener: () => void): () => void {
  instanceListeners.add(listener);
  return () => void instanceListeners.delete(listener);
}

async function change<T>(path: ApiPath, init: RequestInit): Promise<T> {
  const result = await request<T>(path, init);
  if (path.startsWith("/api/v1/instances")) instanceListeners.forEach((tell) => tell());
  return result;
}

export const api = {
  get<T>(path: ApiPath): Promise<T> {
    return request<T>(path);
  },
  post<T>(path: ApiPath, body?: unknown): Promise<T> {
    return change<T>(path, {
      method: "POST",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  },
  patch<T>(path: ApiPath, body?: unknown): Promise<T> {
    return request<T>(path, {
      method: "PATCH",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  },
  put<T>(path: ApiPath, body?: unknown): Promise<T> {
    return request<T>(path, {
      method: "PUT",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  },
  /** multipart/form-data PUT (a file answer replacing an earlier one). */
  putForm<T>(path: ApiPath, form: FormData): Promise<T> {
    return request<T>(path, { method: "PUT", body: form });
  },
  /** multipart/form-data POST (uploads, /labs/templates publishing). */
  postForm<T>(path: ApiPath, form: FormData): Promise<T> {
    return request<T>(path, { method: "POST", body: form });
  },
  del<T>(path: ApiPath): Promise<T> {
    return change<T>(path, { method: "DELETE" });
  },
};
