export const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api";
export const API_BASE = API_BASE_URL;

export type ApiList<T = Record<string, unknown>> = {
  count?: number;
  next?: string | null;
  previous?: string | null;
  results?: T[];
};

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
    this.name = "ApiError";
  }
}

type ErrorPayload = { detail?: unknown } & Record<string, unknown>;
let csrfToken: string | null = null;
let csrfRequest: Promise<string> | null = null;
let refreshRequest: Promise<unknown> | null = null;
const DEFAULT_TIMEOUT_MS = 20_000;
// ForgeAI can perform live research and wait for model output in one request.
// Allow the API's 120-second server timeout to surface before the browser aborts.
const FORGEAI_CHAT_TIMEOUT_MS = 125_000;

export class ApiTimeoutError extends Error {
  constructor(timeoutMs: number) {
    super(`The service did not respond within ${timeoutMs / 1000} seconds. Try again or check Connector Manager.`);
    this.name = "ApiTimeoutError";
  }
}

async function fetchWithTimeout(input: RequestInfo | URL, options: RequestInit = {}, timeoutMs = DEFAULT_TIMEOUT_MS) {
  const controller = new AbortController();
  const externalSignal = options.signal;
  const abortFromCaller = () => controller.abort(externalSignal?.reason);
  if (externalSignal?.aborted) abortFromCaller();
  else externalSignal?.addEventListener("abort", abortFromCaller, { once: true });
  const timer = globalThis.setTimeout(() => controller.abort(new DOMException("Request timed out", "TimeoutError")), timeoutMs);
  try {
    return await fetch(input, { ...options, signal: controller.signal });
  } catch (error) {
    if (controller.signal.aborted && !externalSignal?.aborted) {
      throw new ApiTimeoutError(timeoutMs);
    }
    throw error;
  } finally {
    globalThis.clearTimeout(timer);
    externalSignal?.removeEventListener("abort", abortFromCaller);
  }
}

function isUnsafe(method?: string) {
  return !["GET", "HEAD", "OPTIONS", "TRACE"].includes((method ?? "GET").toUpperCase());
}

async function parseResponse(response: Response): Promise<unknown> {
  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) return response.json().catch(() => ({}));
  return response.text().catch(() => "");
}

function errorMessage(body: unknown, status: number) {
  if (body && typeof body === "object" && "detail" in body) return String((body as ErrorPayload).detail ?? "");
  if (typeof body === "string" && body.trim()) return body.trim();
  return `Request failed with HTTP ${status}`;
}

async function getCsrfToken(force = false): Promise<string> {
  if (force) {
    csrfToken = null;
    csrfRequest = null;
  }
  if (csrfToken) return csrfToken;
  if (!csrfRequest) {
    csrfRequest = fetchWithTimeout(`${API_BASE_URL}/auth/csrf/`, {
      method: "GET",
      credentials: "include",
      cache: "no-store",
    }).then(async (response) => {
      const body = await parseResponse(response);
      if (!response.ok || !body || typeof body !== "object" || !("csrfToken" in body)) {
        throw new ApiError(errorMessage(body, response.status), response.status);
      }
      csrfToken = String((body as { csrfToken: unknown }).csrfToken);
      return csrfToken;
    }).finally(() => {
      csrfRequest = null;
    });
  }
  return csrfRequest;
}

async function refreshSession() {
  if (!refreshRequest) {
    const refresh = () => requestJson<{ refreshed: boolean }>("/auth/refresh/", { method: "POST" }, false, true);
    // Cookies stay HttpOnly. Only the refresh operation is shared between tabs.
    const operation = typeof navigator !== "undefined" && navigator.locks
      ? navigator.locks.request("forgegov-session-refresh", refresh)
      : refresh();
    refreshRequest = operation.finally(() => { refreshRequest = null; });
  }
  return refreshRequest;
}

async function requestJson<T>(path: string, options: RequestInit = {}, allowRefresh = true, allowCsrfRetry = true): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers = new Headers(options.headers ?? {});
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (isUnsafe(method)) headers.set("X-CSRFToken", await getCsrfToken());

  const response = await fetchWithTimeout(`${API_BASE_URL}${path}`, {
    ...options,
    method,
    headers,
    cache: options.cache ?? "no-store",
    credentials: "include",
  }, path === "/ai/chat/" && method === "POST" ? FORGEAI_CHAT_TIMEOUT_MS : DEFAULT_TIMEOUT_MS);
  const body = await parseResponse(response);

  const refreshBlocked = ["/auth/csrf/", "/auth/login/", "/auth/register/", "/auth/refresh/", "/auth/logout/"].includes(path);
  if (response.status === 401 && allowRefresh && !refreshBlocked) {
    // A different tab may already have rotated the cookie. Retry the original
    // request once even if this refresh lost that race; the API still checks it.
    const refreshFailure = await refreshSession().then(
      () => null,
      (error: unknown) => ({ error }),
    );
    try {
      return await requestJson<T>(path, options, false, true);
    } catch (error) {
      // An expired access cookie does not establish sign-out when refresh
      // could not reach the service or complete its security checks.
      if (error instanceof ApiError && error.status === 401 && refreshFailure) {
        const refreshError = refreshFailure.error;
        if (!(refreshError instanceof ApiError && refreshError.status === 401)) {
          throw new Error("Could not renew your session.", { cause: refreshError });
        }
      }
      throw error;
    }
  }

  const message = errorMessage(body, response.status);
  if (response.status === 403 && allowCsrfRetry && message.toLowerCase().includes("csrf")) {
    await getCsrfToken(true);
    return requestJson<T>(path, options, allowRefresh, false);
  }

  if (response.status === 403 && body && typeof body === "object" && "code" in body && body.code === "subscription_required" && typeof window !== "undefined" && window.location.pathname !== "/billing") {
    window.dispatchEvent(new Event("forgegov:subscription-required"));
  }
  if (!response.ok) throw new ApiError(message, response.status);
  return body as T;
}

export async function apiGet<T>(path: string): Promise<T> {
  return requestJson<T>(path);
}

export async function apiPost<T>(path: string, payload: unknown): Promise<T> {
  return requestJson<T>(path, { method: "POST", body: JSON.stringify(payload) });
}

export async function apiPatch<T>(path: string, payload: unknown): Promise<T> {
  return requestJson<T>(path, { method: "PATCH", body: JSON.stringify(payload) });
}

export async function apiDelete(path: string): Promise<void> {
  await requestJson<unknown>(path, { method: "DELETE" });
}

export async function authFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const allowRefresh = path === "/auth/me/" || path === "/auth/workspaces/" || !path.startsWith("/auth/");
  return requestJson<T>(path, options, allowRefresh);
}

export function normalizeList<T>(payload: T[] | ApiList<T>): T[] {
  if (Array.isArray(payload)) return payload;
  return payload.results ?? [];
}

export async function checkBackend(): Promise<boolean> {
  try {
    const response = await fetchWithTimeout(`${API_BASE_URL}/health/`, { cache: "no-store", credentials: "include" });
    return response.ok;
  } catch {
    return false;
  }
}
