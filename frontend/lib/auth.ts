/**
 * Authentication core.
 *
 * Security rules:
 * - The access token lives ONLY in module memory — never localStorage or
 *   sessionStorage (XSS cannot exfiltrate a persisted long-lived token).
 * - The refresh token is an HttpOnly cookie. Browser calls are
 *   SAME-ORIGIN (/api/*) and proxied server-side by the Next.js BFF
 *   route (app/api/[...path]/route.ts) to BACKEND_INTERNAL_URL, so the
 *   cookie is first-party to the frontend origin even when frontend
 *   and backend are different sites (Vercel + Render). No third-party
 *   cookie reliance.
 * - The CSRF token is returned in login/refresh response bodies
 *   (bound to the refresh session), kept in module memory only, and
 *   sent as X-CSRF-Token on sensitive operations. The readable
 *   `codelab_csrf` cookie (first-party via BFF) is only a reload
 *   bootstrap fallback before the first refresh response.
 * - Only the selected tenant id (not a credential) is kept in
 *   sessionStorage so a page reload restores tenant context.
 * - Refresh is single-flight: concurrent 401s share one refresh call.
 */
import type { AuthResponse, Membership, User } from "./types";

/**
 * API base: empty = same-origin BFF proxy (default, works cross-site).
 * NEXT_PUBLIC_API_URL overrides only for direct same-site deployments
 * (e.g. app.example.com -> api.example.com) where cookies are
 * first-party to the registrable domain.
 */
export const API_URL =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

// --- In-memory credential state (never persisted) --------------------------
let accessToken: string | null = null;
let csrfTokenMemory: string | null = null;
let selectedTenantId: string | null = null;
const TENANT_KEY = "codelab-tenant-id";

export function getAccessToken(): string | null {
  return accessToken;
}
export function setAccessToken(token: string | null): void {
  accessToken = token;
  if (token === null) csrfTokenMemory = null;
}

export function getCsrfToken(): string | null {
  return csrfTokenMemory;
}
export function setCsrfToken(token: string | null): void {
  csrfTokenMemory = token;
}

/** Store access + CSRF tokens from a login/refresh response (memory only). */
function storeAuthResponse(res: AuthResponse): AuthResponse {
  setAccessToken(res.access_token);
  if (res.csrf_token) setCsrfToken(res.csrf_token);
  return res;
}

export function getSelectedTenantId(): string | null {
  if (selectedTenantId) return selectedTenantId;
  try {
    selectedTenantId = window.sessionStorage.getItem(TENANT_KEY);
  } catch {
    /* storage unavailable */
  }
  return selectedTenantId;
}
export function setSelectedTenantId(id: string | null): void {
  selectedTenantId = id;
  try {
    if (id) window.sessionStorage.setItem(TENANT_KEY, id);
    else window.sessionStorage.removeItem(TENANT_KEY);
  } catch {
    /* storage unavailable */
  }
}

export function csrfToken(): string | null {
  if (csrfTokenMemory) return csrfTokenMemory;
  // Reload bootstrap fallback: first-party (via BFF) readable cookie.
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(/(?:^|;\s*)codelab_csrf=([^;]*)/);
  return match ? decodeURIComponent(match[1]) : null;
}

// --- Low-level request helper (shared with lib/api.ts) ---------------------
export async function rawRequest<T>(
  path: string,
  init?: RequestInit,
  opts?: { csrf?: boolean; auth?: boolean; tenant?: boolean },
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((init?.headers as Record<string, string>) || {}),
  };
  if (opts?.auth !== false && accessToken) {
    headers["Authorization"] = `Bearer ${accessToken}`;
  }
  if (opts?.tenant !== false) {
    const tenantId = getSelectedTenantId();
    if (tenantId) headers["X-Tenant-Id"] = tenantId;
  }
  if (opts?.csrf) {
    const token = csrfToken();
    if (token) headers["X-CSRF-Token"] = token;
  }
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      headers,
      credentials: "include",
    });
  } catch {
    throw new ApiError(
      API_URL
        ? `Cannot reach the backend at ${API_URL}.`
        : "Cannot reach the API via the same-origin proxy.",
      0,
    );
  }
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail))
        detail = body.detail
          .map((d) => (d as { msg?: string })?.msg || JSON.stringify(d))
          .join("; ");
    } catch {
      /* keep default message */
    }
    throw new ApiError(detail, res.status);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

// --- Refresh (single-flight) ------------------------------------------------
let refreshInFlight: Promise<AuthResponse> | null = null;

export function refreshSession(): Promise<AuthResponse> {
  if (!refreshInFlight) {
    refreshInFlight = rawRequest<AuthResponse>(
      "/api/auth/refresh",
      { method: "POST" },
      { csrf: true, auth: false, tenant: false },
    )
      .then((res) => storeAuthResponse(res))
      .finally(() => {
        refreshInFlight = null;
      });
  }
  return refreshInFlight;
}

/** Authenticated request with one refresh-and-retry on 401. */
export async function authedRequest<T>(
  path: string,
  init?: RequestInit,
  opts?: { csrf?: boolean },
): Promise<T> {
  try {
    return await rawRequest<T>(path, init, { csrf: opts?.csrf });
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) {
      await refreshSession(); // throws if refresh fails (session gone)
      return rawRequest<T>(path, init, { csrf: opts?.csrf });
    }
    throw e;
  }
}

/** Sensitive cookie-session operations requiring the CSRF header. */
export function sensitiveRequest<T>(path: string, init?: RequestInit): Promise<T> {
  return authedRequest<T>(path, init, { csrf: true });
}

// --- Auth API ----------------------------------------------------------------
export interface RegisterResponse {
  user: User;
  verification_token?: string; // dev only, when email delivery is disabled
}

export const authApi = {
  register: (name: string, email: string, password: string) =>
    rawRequest<RegisterResponse>(
      "/api/auth/register",
      { method: "POST", body: JSON.stringify({ name, email, password }) },
      { auth: false, tenant: false },
    ),
  verifyEmail: (token: string) =>
    rawRequest<{ verified: boolean }>(
      "/api/auth/verify-email",
      { method: "POST", body: JSON.stringify({ token }) },
      { auth: false, tenant: false },
    ),
  login: async (email: string, password: string): Promise<AuthResponse> => {
    const res = await rawRequest<AuthResponse>(
      "/api/auth/login",
      { method: "POST", body: JSON.stringify({ email, password }) },
      { auth: false, tenant: false },
    );
    return storeAuthResponse(res);
  },
  logout: async (): Promise<void> => {
    try {
      await rawRequest("/api/auth/logout", { method: "POST" }, { csrf: true });
    } finally {
      setAccessToken(null);
    }
  },
  logoutAll: async (): Promise<void> => {
    try {
      await rawRequest("/api/auth/logout-all", { method: "POST" }, { csrf: true });
    } finally {
      setAccessToken(null);
    }
  },
  me: () =>
    authedRequest<{ user: User; memberships: Membership[] }>("/api/auth/me"),
  forgotPassword: (email: string) =>
    rawRequest<{ reset_token?: string }>(
      "/api/auth/forgot-password",
      { method: "POST", body: JSON.stringify({ email }) },
      { auth: false, tenant: false },
    ),
  resetPassword: (token: string, newPassword: string) =>
    rawRequest(
      "/api/auth/reset-password",
      {
        method: "POST",
        body: JSON.stringify({ token, new_password: newPassword }),
      },
      { auth: false, tenant: false },
    ),
  changePassword: (currentPassword: string, newPassword: string) =>
    sensitiveRequest("/api/auth/change-password", {
      method: "POST",
      body: JSON.stringify({
        current_password: currentPassword,
        new_password: newPassword,
      }),
    }),
};
