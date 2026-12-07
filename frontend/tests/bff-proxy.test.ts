import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { GET, POST } from "@/app/api/[...path]/route";

const fetchMock = vi.fn();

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

describe("BFF proxy route handler", () => {
  it("forwards method/body/cookie/csrf/auth/tenant/origin and returns set-cookie", async () => {
    const upstreamHeaders = new Headers({
      "content-type": "application/json",
      "x-correlation-id": "corr-1",
    });
    upstreamHeaders.append(
      "set-cookie",
      "codelab_refresh=secret; HttpOnly; Path=/api/auth; SameSite=Lax",
    );
    upstreamHeaders.append("set-cookie", "codelab_csrf=csrf-1; Path=/");
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ access_token: "tok", csrf_token: "csrf-1" }), {
        status: 200,
        headers: upstreamHeaders,
      }),
    );

    const request = new Request("https://app.example.com/api/auth/login", {
      method: "POST",
      headers: {
        "content-type": "application/json",
        cookie: "codelab_refresh=old; other=1",
        "x-csrf-token": "csrf-0",
        "x-tenant-id": "t1",
        authorization: "Bearer abc",
        origin: "https://app.example.com",
      },
      body: JSON.stringify({ email: "a@b.c", password: "pw" }),
    });
    const res = await POST(request, ctx(["auth", "login"]));

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://backend-internal:8000/api/auth/login");
    expect(init.method).toBe("POST");
    const forwarded = init.headers as Headers;
    expect(forwarded.get("cookie")).toContain("codelab_refresh=old");
    expect(forwarded.get("x-csrf-token")).toBe("csrf-0");
    expect(forwarded.get("x-tenant-id")).toBe("t1");
    expect(forwarded.get("authorization")).toBe("Bearer abc");
    expect(forwarded.get("origin")).toBe("https://app.example.com");
    expect(forwarded.get("content-type")).toBe("application/json");

    expect(res.status).toBe(200);
    expect(res.headers.get("content-type")).toContain("application/json");
    expect(res.headers.get("cache-control")).toBe("no-store");
    const setCookies = res.headers.getSetCookie();
    expect(setCookies).toHaveLength(2);
    expect(setCookies[0]).toContain("codelab_refresh=secret");
    expect(setCookies[0]).toContain("HttpOnly");
    expect(setCookies[1]).toContain("codelab_csrf=csrf-1");
    await expect(res.json()).resolves.toMatchObject({ csrf_token: "csrf-1" });
  });

  it("preserves query string and encodes path segments", async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ files: [] }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );
    const request = new Request(
      "https://app.example.com/api/workspaces/7/files/content?path=app%2Fmain.py",
      { headers: { authorization: "Bearer abc" } },
    );
    const res = await GET(request, ctx(["workspaces", "7", "files", "content"]));
    expect(res.status).toBe(200);
    expect(fetchMock.mock.calls[0][0]).toBe(
      "http://backend-internal:8000/api/workspaces/7/files/content?path=app%2Fmain.py",
    );
    expect(fetchMock.mock.calls[0][1].body).toBeUndefined();
  });

  it("passes through upstream error status and body", async () => {
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ detail: "CSRF token invalid" }), {
        status: 403,
        headers: { "content-type": "application/json" },
      }),
    );
    const res = await POST(
      new Request("https://app.example.com/api/auth/refresh", { method: "POST" }),
      ctx(["auth", "refresh"]),
    );
    expect(res.status).toBe(403);
    await expect(res.json()).resolves.toEqual({ detail: "CSRF token invalid" });
  });

  it("returns 502 JSON when backend is unreachable", async () => {
    fetchMock.mockRejectedValue(new Error("ECONNREFUSED"));
    const res = await GET(
      new Request("https://app.example.com/api/health"),
      ctx(["health"]),
    );
    expect(res.status).toBe(502);
    await expect(res.json()).resolves.toMatchObject({
      detail: expect.stringContaining("unreachable"),
    });
  });
});
