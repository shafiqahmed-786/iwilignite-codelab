import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { GET, POST } from "@/app/api/[...path]/route";

const fetchMock = vi.fn();
const GOOGLE =
  "https://accounts.google.com/o/oauth2/v2/auth?client_id=x&state=abc&response_type=code";

beforeEach(() => {
  vi.clearAllMocks();
  process.env.BACKEND_INTERNAL_URL = "http://backend-internal:8000";
  globalThis.fetch = fetchMock as unknown as typeof fetch;
});

afterEach(() => {
  delete process.env.BACKEND_INTERNAL_URL;
});

function ctx(path: string[]) {
  return { params: Promise.resolve({ path }) };
}

function redirectResponse(location: string) {
  const headers = new Headers({ location });
  headers.append(
    "set-cookie",
    "oauth_state=state-1; HttpOnly; Path=/api/auth; SameSite=Lax",
  );
  return new Response(null, { status: 302, headers });
}

async function login() {
  return GET(
    new Request("https://app.example.com/api/auth/google/login"),
    ctx(["auth", "google", "login"]),
  );
}

describe("BFF Google OAuth redirect handling", () => {
  it("forwards a valid Google authorization redirect with set-cookie", async () => {
    fetchMock.mockResolvedValue(redirectResponse(GOOGLE));
    const res = await login();
    expect(res.status).toBe(302);
    expect(res.headers.get("location")).toBe(GOOGLE);
    expect(res.headers.getSetCookie()[0]).toContain("oauth_state=state-1");
  });

  it.each([
    ["evil host", "https://evil.example.com/o/oauth2/v2/auth?state=abc"],
    ["google subdomain lookalike", "https://accounts.google.com.evil.com/o/oauth2/v2/auth"],
    ["http downgrade", "http://accounts.google.com/o/oauth2/v2/auth?state=abc"],
    ["wrong path", "https://accounts.google.com/o/oauth2/v2/token"],
    ["javascript scheme", "javascript:alert(1)"],
    ["userinfo", "https://user:pass@accounts.google.com/o/oauth2/v2/auth"],
    ["malformed", "not a url"],
    ["relative", "/o/oauth2/v2/auth?state=abc"],
  ])("rejects %s redirect with 502 and no Location", async (_name, loc) => {
    fetchMock.mockResolvedValue(redirectResponse(loc));
    const res = await login();
    expect(res.status).toBe(502);
    expect(res.headers.get("location")).toBeNull();
    await expect(res.json()).resolves.toMatchObject({
      detail: expect.stringContaining("redirect rejected"),
    });
  });

  it("rejects CRLF/header-injection Location", async () => {
    // Real Headers refuse CRLF values, so mock the upstream shape the
    // proxy consumes to prove the validator itself rejects it.
    fetchMock.mockResolvedValue({
      status: 302,
      body: null,
      headers: {
        get: (name: string) =>
          name === "location"
            ? "https://accounts.google.com/o/oauth2/v2/auth\r\nSet-Cookie: evil=1"
            : null,
        getSetCookie: () => [],
      },
    });
    const res = await login();
    expect(res.status).toBe(502);
    expect(res.headers.get("location")).toBeNull();
    expect(res.headers.getSetCookie()).toHaveLength(0);
  });

  it("ordinary JSON responses are unaffected", async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ access_token: "tok" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );
    const res = await POST(
      new Request("https://app.example.com/api/auth/login", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ email: "a@b.c", password: "pw" }),
      }),
      ctx(["auth", "login"]),
    );
    expect(res.status).toBe(200);
    expect(res.headers.get("location")).toBeNull();
    await expect(res.json()).resolves.toMatchObject({ access_token: "tok" });
  });
});
