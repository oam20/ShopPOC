export interface ApiErrorPayload {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;

  constructor(status: number, payload: ApiErrorPayload) {
    super(payload.message);
    this.status = status;
    this.code = payload.code;
    this.details = payload.details;
  }
}

export interface UserPublic {
  id: string;
  email: string;
  full_name: string;
  role: string;
  is_active: boolean;
  created_at: string;
}

export interface AuthResponse {
  user: UserPublic;
}

async function rawFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const method = (init.method || "GET").toUpperCase();
  const headers = new Headers(init.headers);

  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  // ADR-005 CSRF protection: attach custom header on state-changing requests
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    headers.set("X-Requested-With", "XMLHttpRequest");
  }

  return fetch(path, {
    ...init,
    method,
    headers,
    // Always include HttpOnly auth cookies on same-origin /api/* calls
    credentials: "include",
  });
}

const NO_REFRESH_PATHS = new Set([
  "/api/v1/auth/login",
  "/api/v1/auth/register",
  "/api/v1/auth/refresh",
  "/api/v1/auth/logout",
]);

let inflightRefresh: Promise<boolean> | null = null;

async function refreshSessionOnce(): Promise<boolean> {
  // Share one refresh request across concurrent 401s so token rotation never triggers reuse detection.
  if (!inflightRefresh) {
    inflightRefresh = rawFetch("/api/v1/auth/refresh", { method: "POST" })
      .then((res) => res.ok)
      .catch(() => false)
      .finally(() => {
        inflightRefresh = null;
      });
  }
  return inflightRefresh;
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  let res = await rawFetch(path, init);

  // If access token expired (401), try silent refresh once (including for /auth/me)
  if (res.status === 401 && !NO_REFRESH_PATHS.has(path)) {
    const refreshed = await refreshSessionOnce();
    if (refreshed) {
      res = await rawFetch(path, init);
    }
  }

  if (!res.ok) {
    let payload: ApiErrorPayload = {
      code: "REQUEST_FAILED",
      message: `Request failed with status ${res.status}`,
      details: {},
    };
    try {
      const body = (await res.json()) as { error?: ApiErrorPayload };
      if (body?.error) {
        payload = body.error;
      }
    } catch {
      // Non-JSON error response; keep fallback payload
    }
    throw new ApiError(res.status, payload);
  }

  if (res.status === 204) {
    return undefined as T;
  }

  return (await res.json()) as T;
}

export const authApi = {
  me: () => apiFetch<UserPublic>("/api/v1/auth/me"),
  register: (input: { email: string; password: string; full_name: string }) =>
    apiFetch<AuthResponse>("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  login: (input: { email: string; password: string }) =>
    apiFetch<AuthResponse>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify(input),
    }),
  logout: () =>
    apiFetch<void>("/api/v1/auth/logout", {
      method: "POST",
    }),
};
