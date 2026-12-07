import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const replaceMock = vi.fn();
const pushMock = vi.fn();
let searchParamsMock = new URLSearchParams();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: replaceMock, push: pushMock }),
  useSearchParams: () => searchParamsMock,
}));

import AuthProvider from "@/components/AuthProvider";
import { TenantSelector } from "@/components/AuthShell";
import LoginPage from "@/app/login/page";
import ForgotPasswordPage from "@/app/forgot-password/page";
import ResetPasswordPage from "@/app/reset-password/page";
import AcceptInvitationPage from "@/app/accept-invitation/page";
import { api } from "@/lib/api";
import {
  authApi,
  getAccessToken,
  getCsrfToken,
  getSelectedTenantId,
  setAccessToken,
  setCsrfToken,
  setSelectedTenantId,
} from "@/lib/auth";

const user = {
  id: "u1",
  name: "Shafiq Ahmed",
  email: "shafiq@example.com",
  email_verified: true,
  status: "active",
  is_super_admin: false,
};
const memberships = [
  {
    tenant_id: "t1",
    tenant_name: "Acme Hiring",
    tenant_slug: "acme",
    role: "candidate",
    status: "active",
  },
  {
    tenant_id: "t2",
    tenant_name: "Beta Labs",
    tenant_slug: "beta",
    role: "tenant_admin",
    status: "active",
  },
];

function jsonResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as Response;
}

const fetchMock = vi.fn();

beforeEach(() => {
  vi.clearAllMocks();
  searchParamsMock = new URLSearchParams();
  setAccessToken(null);
  setCsrfToken(null);
  setSelectedTenantId(null);
  localStorage.clear();
  sessionStorage.clear();
  document.cookie = "codelab_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT";
  globalThis.fetch = fetchMock as unknown as typeof fetch;
});

describe("login flow", () => {
  it("logs in, keeps the access token in memory only, and redirects home", async () => {
    fetchMock.mockImplementation(async (url: string) => {
      if (String(url).endsWith("/api/auth/refresh"))
        return jsonResponse({ detail: "no session" }, 401);
      if (String(url).endsWith("/api/auth/login"))
        return jsonResponse({ access_token: "tok-123", csrf_token: "csrf-body", user, memberships });
      throw new Error(`unexpected fetch ${url}`);
    });
    render(
      <AuthProvider>
        <LoginPage />
      </AuthProvider>,
    );
    await userEvent.type(screen.getByLabelText(/email/i), "shafiq@example.com");
    await userEvent.type(screen.getByLabelText(/password/i), "correct horse battery");
    await userEvent.click(screen.getByRole("button", { name: /sign in/i }));

    await waitFor(() => expect(replaceMock).toHaveBeenCalledWith("/"));
    expect(getAccessToken()).toBe("tok-123");
    expect(getCsrfToken()).toBe("csrf-body");
    expect(localStorage.length).toBe(0);
    expect(JSON.stringify(sessionStorage)).not.toContain("csrf-body");
    // Token must never be persisted.
    expect(localStorage.length).toBe(0);
    expect(JSON.stringify(sessionStorage)).not.toContain("tok-123");
    // First active membership selected as tenant context.
    expect(getSelectedTenantId()).toBe("t1");
    const loginCall = fetchMock.mock.calls.find(([u]) =>
      String(u).endsWith("/api/auth/login"),
    );
    expect(loginCall?.[1]?.credentials).toBe("include");
    // Same-origin BFF path, not a cross-site backend URL.
    expect(String(loginCall?.[0])).toBe("/api/auth/login");
  });

  it("shows the backend error on invalid credentials", async () => {
    fetchMock.mockImplementation(async (url: string) => {
      if (String(url).endsWith("/api/auth/refresh"))
        return jsonResponse({ detail: "no session" }, 401);
      return jsonResponse({ detail: "Invalid email or password" }, 401);
    });
    render(
      <AuthProvider>
        <LoginPage />
      </AuthProvider>,
    );
    await userEvent.type(screen.getByLabelText(/email/i), "shafiq@example.com");
    await userEvent.type(screen.getByLabelText(/password/i), "wrong-password");
    await userEvent.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Invalid email or password",
    );
    expect(getAccessToken()).toBeNull();
  });
});

describe("auth header attachment", () => {
  it("attaches Authorization + X-Tenant-Id and includes credentials", async () => {
    setAccessToken("tok-abc");
    setSelectedTenantId("t2");
    fetchMock.mockResolvedValue(jsonResponse({ tasks: [] }));
    await api.listTasks();
    const [, init] = fetchMock.mock.calls[0];
    expect(init.headers["Authorization"]).toBe("Bearer tok-abc");
    expect(init.headers["X-Tenant-Id"]).toBe("t2");
    expect(init.credentials).toBe("include");
  });

  it("refreshes once (single-flight, CSRF header) on 401 and retries", async () => {
    setAccessToken("expired");
    setCsrfToken("csrf-xyz");
    setSelectedTenantId("t1");
    let taskCalls = 0;
    fetchMock.mockImplementation(async (url: string) => {
      if (String(url).endsWith("/api/auth/refresh"))
        return jsonResponse({ access_token: "fresh", csrf_token: "csrf-rotated", user, memberships });
      taskCalls += 1;
      return taskCalls === 1
        ? jsonResponse({ detail: "expired" }, 401)
        : jsonResponse({ tasks: [] });
    });
    await Promise.all([api.listTasks(), api.listAssignments()]);
    const refreshCalls = fetchMock.mock.calls.filter(([u]) =>
      String(u).endsWith("/api/auth/refresh"),
    );
    expect(refreshCalls.length).toBe(1);
    expect(refreshCalls[0][1].headers["X-CSRF-Token"]).toBe("csrf-xyz");
    expect(getAccessToken()).toBe("fresh");
    expect(getCsrfToken()).toBe("csrf-rotated");
  });
});

describe("tenant selector", () => {
  it("renders all memberships and switches tenant context", async () => {
    fetchMock.mockImplementation(async (url: string) => {
      if (String(url).endsWith("/api/auth/refresh"))
        return jsonResponse({ access_token: "tok", user, memberships });
      throw new Error(`unexpected fetch ${url}`);
    });
    render(
      <AuthProvider>
        <TenantSelector />
      </AuthProvider>,
    );
    const select = await screen.findByLabelText(/select organization/i);
    expect(screen.getByRole("option", { name: /acme hiring/i })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: /beta labs/i })).toBeInTheDocument();
    await userEvent.selectOptions(select, "t2");
    expect(getSelectedTenantId()).toBe("t2");
    expect(sessionStorage.getItem("codelab-tenant-id")).toBe("t2");
  });
});

describe("sensitive operations send memory CSRF token", () => {
  it("logout, change-password and session revoke include X-CSRF-Token", async () => {
    setAccessToken("tok");
    setCsrfToken("csrf-mem");
    setSelectedTenantId("t1");
    fetchMock.mockResolvedValue(jsonResponse({ detail: "ok" }));
    await authApi.changePassword("old-password-1", "new-password-2");
    await api.revokeSession("sess-1");
    await authApi.logout();
    const byPath = (suffix: string) =>
      fetchMock.mock.calls.find(([u]) => String(u).endsWith(suffix));
    for (const suffix of [
      "/api/auth/change-password",
      "/api/auth/sessions/sess-1",
      "/api/auth/logout",
    ]) {
      expect(byPath(suffix)?.[1]?.headers["X-CSRF-Token"]).toBe("csrf-mem");
    }
    // Logout clears in-memory credentials.
    expect(getAccessToken()).toBeNull();
    expect(getCsrfToken()).toBeNull();
  });
});

describe("password reset flow", () => {
  it("requests reset link without exposing token in production responses", async () => {
    fetchMock.mockResolvedValue(
      jsonResponse({ detail: "If the account exists, a reset token was issued" }),
    );
    render(<ForgotPasswordPage />);
    await userEvent.type(screen.getByLabelText(/email/i), "candidate.demo@example.com");
    await userEvent.click(screen.getByRole("button", { name: /send reset link/i }));
    expect(await screen.findByText(/a reset link is on its way/i)).toBeInTheDocument();
    expect(screen.queryByText(/dev reset token/i)).not.toBeInTheDocument();
  });

  it("prefills token from URL, validates confirmation, and shows success", async () => {
    searchParamsMock = new URLSearchParams("token=reset-tok-123");
    fetchMock.mockResolvedValue(
      jsonResponse({ detail: "Password updated; all sessions revoked" }),
    );
    render(<ResetPasswordPage />);
    const tokenInput = screen.getByLabelText(/reset token/i) as HTMLInputElement;
    expect(tokenInput.value).toBe("reset-tok-123");
    expect(screen.getByText(/reset token loaded from your email link/i)).toBeInTheDocument();

    await userEvent.type(screen.getByLabelText(/^new password$/i), "StrongPassword123!");
    await userEvent.type(screen.getByLabelText(/confirm new password/i), "DifferentPassword123!");
    await userEvent.click(screen.getByRole("button", { name: /set new password/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/passwords do not match/i);
    expect(fetchMock).not.toHaveBeenCalled();

    await userEvent.clear(screen.getByLabelText(/confirm new password/i));
    await userEvent.type(screen.getByLabelText(/confirm new password/i), "StrongPassword123!");
    await userEvent.click(screen.getByRole("button", { name: /set new password/i }));

    expect(await screen.findByRole("status")).toHaveTextContent(/password updated successfully/i);
    expect(screen.getByRole("link", { name: /sign in with new password/i })).toHaveAttribute("href", "/login");
    const [, init] = fetchMock.mock.calls[0];
    expect(JSON.parse(String(init.body))).toEqual({
      token: "reset-tok-123",
      new_password: "StrongPassword123!",
    });
  });

  it("shows clear invalid-token and expired-token error messages", async () => {
    searchParamsMock = new URLSearchParams("token=bad-tok");
    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "Invalid token" }, 400));
    render(<ResetPasswordPage />);
    await userEvent.type(screen.getByLabelText(/^new password$/i), "StrongPassword123!");
    await userEvent.type(screen.getByLabelText(/confirm new password/i), "StrongPassword123!");
    await userEvent.click(screen.getByRole("button", { name: /set new password/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/invalid reset token/i);

    fetchMock.mockResolvedValueOnce(jsonResponse({ detail: "Token has expired" }, 400));
    await userEvent.click(screen.getByRole("button", { name: /set new password/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/has expired/i);
  });
});

describe("invitation acceptance flow", () => {
  it("prompts unauthenticated user to sign in or register with next redirect", async () => {
    searchParamsMock = new URLSearchParams("token=inv-tok-1");
    fetchMock.mockResolvedValue(jsonResponse({ detail: "no session" }, 401));
    render(
      <AuthProvider>
        <AcceptInvitationPage />
      </AuthProvider>,
    );
    const signInLink = await screen.findByRole("link", { name: /sign in to accept/i });
    expect(signInLink).toHaveAttribute(
      "href",
      "/login?next=%2Faccept-invitation%3Ftoken%3Dinv-tok-1",
    );
    expect(screen.getByRole("link", { name: /create an account/i })).toHaveAttribute(
      "href",
      "/register?next=%2Faccept-invitation%3Ftoken%3Dinv-tok-1",
    );
  });

  it("auto-accepts invitation token from URL when signed in", async () => {
    searchParamsMock = new URLSearchParams("token=inv-tok-1");
    fetchMock.mockImplementation(async (url: string) => {
      if (String(url).endsWith("/api/auth/refresh"))
        return jsonResponse({ access_token: "tok", csrf_token: "csrf", user, memberships });
      if (String(url).endsWith("/api/invitations/accept"))
        return jsonResponse({ tenant: { id: "t1", name: "Acme Hiring", slug: "acme", status: "active" }, role: "candidate" });
      if (String(url).endsWith("/api/auth/me"))
        return jsonResponse({ user, memberships });
      throw new Error(`unexpected fetch ${url}`);
    });
    render(
      <AuthProvider>
        <AcceptInvitationPage />
      </AuthProvider>,
    );
    expect(await screen.findByRole("status")).toHaveTextContent(/joined acme hiring as candidate/i);
    expect(screen.getByRole("link", { name: /go to assessments/i })).toHaveAttribute("href", "/");
  });
});
