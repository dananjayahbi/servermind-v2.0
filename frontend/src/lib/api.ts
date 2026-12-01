"use client";

import type { SessionBootstrap } from "@/types";

const TOKEN_KEY = "servermind.operator.token";
const SESSION_KEY = "servermind.operator.session";

let cachedToken: string | null = null;
let cachedSession: SessionBootstrap | null = null;
let bootstrapPromise: Promise<SessionBootstrap> | null = null;

export class ApiError extends Error {
  code: string;
  status: number;
  details: Record<string, unknown>;

  constructor(message: string, code = "API_ERROR", status = 500, details: Record<string, unknown> = {}) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

function readStored(): { token: string; session: SessionBootstrap } | null {
  if (typeof window === "undefined") return null;
  try {
    const token = window.sessionStorage.getItem(TOKEN_KEY);
    const raw = window.sessionStorage.getItem(SESSION_KEY);
    if (!token || !raw) return null;
    return { token, session: JSON.parse(raw) as SessionBootstrap };
  } catch {
    return null;
  }
}

function store(session: SessionBootstrap) {
  cachedToken = session.token;
  cachedSession = session;
  if (typeof window !== "undefined") {
    window.sessionStorage.setItem(TOKEN_KEY, session.token);
    window.sessionStorage.setItem(SESSION_KEY, JSON.stringify(session));
  }
}

export async function bootstrapSession(force = false): Promise<SessionBootstrap> {
  if (!force && cachedSession && cachedToken) return cachedSession;
  if (!force) {
    const stored = readStored();
    if (stored) {
      cachedToken = stored.token;
      cachedSession = stored.session;
      return stored.session;
    }
  }
  if (bootstrapPromise && !force) return bootstrapPromise;
  bootstrapPromise = (async () => {
    const response = await fetch("/api/v1/auth/session", {
      method: "GET",
      cache: "no-store",
      headers: { Accept: "application/json" },
    });
    if (!response.ok) {
      throw new ApiError(
        "Cannot reach the ServerMind backend. Is it running?",
        "BACKEND_OFFLINE",
        response.status,
      );
    }
    const session = (await response.json()) as SessionBootstrap;
    store(session);
    return session;
  })();
  try {
    return await bootstrapPromise;
  } finally {
    bootstrapPromise = null;
  }
}

export function currentSession(): SessionBootstrap | null {
  return cachedSession;
}

export async function ensureToken(): Promise<string> {
  if (cachedToken) return cachedToken;
  const session = await bootstrapSession();
  return session.token;
}

export function resetApiSession() {
  cachedToken = null;
  cachedSession = null;
  if (typeof window !== "undefined") {
    window.sessionStorage.removeItem(TOKEN_KEY);
    window.sessionStorage.removeItem(SESSION_KEY);
  }
}

async function parseError(response: Response): Promise<ApiError> {
  let code = `HTTP_${response.status}`;
  let message = response.statusText || "Request failed";
  let details: Record<string, unknown> = {};
  try {
    const payload = await response.json();
    const error = payload?.error;
    if (error && typeof error === "object") {
      code = String(error.code ?? code);
      message = String(error.message ?? message);
      details = (error.details ?? {}) as Record<string, unknown>;
    } else if (payload?.detail) {
      message = String(payload.detail);
      details = payload as Record<string, unknown>;
    }
  } catch {
    // keep defaults
  }
  return new ApiError(message, code, response.status, details);
}

async function request<T>(path: string, init: RequestInit = {}, retry = true): Promise<T> {
  const token = await ensureToken();
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, {
    ...init,
    headers,
    cache: "no-store",
  });
  if (response.status === 401 && retry) {
    resetApiSession();
    await bootstrapSession(true);
    return request<T>(path, init, false);
  }
  if (!response.ok) {
    throw await parseError(response);
  }
  if (response.status === 204) return undefined as T;
  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    return (await response.json()) as T;
  }
  return (await response.text()) as T;
}

export function apiGet<T>(path: string): Promise<T> {
  return request<T>(path);
}

export function apiPost<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "POST",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export function apiPut<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "PUT",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export function apiPatch<T>(path: string, body?: unknown): Promise<T> {
  return request<T>(path, {
    method: "PATCH",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export function apiDelete<T = void>(path: string): Promise<T> {
  return request<T>(path, { method: "DELETE" });
}

export function apiUpload<T>(path: string, formData: FormData): Promise<T> {
  return request<T>(path, { method: "POST", body: formData });
}

export function apiText(path: string): Promise<string> {
  return request<string>(path);
}
