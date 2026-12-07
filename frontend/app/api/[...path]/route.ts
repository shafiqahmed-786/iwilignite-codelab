/**
 * Same-origin BFF proxy: browser calls /api/* on the frontend origin;
 * this route handler forwards to the backend server-side.
 *
 * Why: when the frontend (e.g. Vercel) and backend (e.g. Render) are
 * different sites, a backend-set refresh cookie is third-party and
 * browsers block/drop it. Through this proxy the HttpOnly refresh
 * cookie is set on the FRONTEND origin (first-party), so login,
 * reload, and refresh work without third-party cookies. The refresh
 * token value never reaches frontend JavaScript.
 *
 * BACKEND_INTERNAL_URL is server-only (never NEXT_PUBLIC_*): it may be
 * a private/internal address unreachable from browsers.
 */
export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const FORWARD_HEADERS = [
  "authorization",
  "content-type",
  "cookie",
  "x-tenant-id",
  "x-csrf-token",
  "x-correlation-id",
  // Backend validates Origin against its allowlist for state-changing
  // cookie requests; forward the browser's original Origin/Referer.
  "origin",
  "referer",
  "user-agent",
  "accept",
];

/**
 * OAuth redirect allowlist. The backend Google login endpoint returns a
 * 302 to Google's authorization endpoint; that Location must reach the
 * browser, but an arbitrary upstream Location must never be forwarded
 * (open-redirect / header-injection risk). Only the exact Google
 * authorization endpoint over HTTPS is permitted.
 */
function validatedOAuthLocation(raw: string | null): string | null {
  if (!raw) return null;
  // Reject CRLF/control/space outright: URL parsers silently strip some
  // of these, which could smuggle a different destination.
  if (/[\u0000-\u0020\u007f]/.test(raw)) return null;
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    return null;
  }
  if (url.protocol !== "https:") return null;
  if (url.hostname !== "accounts.google.com") return null;
  if (url.port !== "" && url.port !== "443") return null;
  if (url.pathname !== "/o/oauth2/v2/auth") return null;
  if (url.username || url.password) return null;
  return url.toString();
}

function backendBase(): string {
  return (process.env.BACKEND_INTERNAL_URL || "http://localhost:8000").replace(
    /\/$/,
    "",
  );
}

async function proxy(
  request: Request,
  context: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  const { path } = await context.params;
  const segments = (path || []).map((s) => encodeURIComponent(s)).join("/");
  const search = new URL(request.url).search;
  const target = `${backendBase()}/api/${segments}${search}`;

  const headers = new Headers();
  for (const name of FORWARD_HEADERS) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }

  const method = request.method.toUpperCase();
  const hasBody = method !== "GET" && method !== "HEAD" && request.body;

  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method,
      headers,
      body: hasBody ? request.body : undefined,
      // Required by Node fetch when streaming a request body.
      ...(hasBody ? { duplex: "half" } : {}),
      redirect: "manual",
      cache: "no-store",
    } as RequestInit);
  } catch {
    return Response.json(
      { detail: "Backend unreachable via BFF proxy" },
      { status: 502, headers: { "Cache-Control": "no-store" } },
    );
  }

  const responseHeaders = new Headers();
  // Redirect handling: forward Location only for a validated Google
  // OAuth authorization redirect. Any other upstream Location is an
  // error, never an open redirect.
  const rawLocation = upstream.headers.get("location");
  if (rawLocation !== null) {
    const location = validatedOAuthLocation(rawLocation);
    if (!location) {
      return Response.json(
        { detail: "Upstream redirect rejected by BFF proxy" },
        { status: 502, headers: { "Cache-Control": "no-store" } },
      );
    }
    responseHeaders.set("location", location);
  }
  const contentType = upstream.headers.get("content-type");
  if (contentType) responseHeaders.set("content-type", contentType);
  const correlation = upstream.headers.get("x-correlation-id");
  if (correlation) responseHeaders.set("x-correlation-id", correlation);
  // Preserve every Set-Cookie (refresh + csrf) as separate headers so
  // they are stored first-party on the frontend origin.
  const setCookies =
    typeof upstream.headers.getSetCookie === "function"
      ? upstream.headers.getSetCookie()
      : [upstream.headers.get("set-cookie")].filter(Boolean) as string[];
  for (const cookie of setCookies) {
    responseHeaders.append("set-cookie", cookie);
  }
  responseHeaders.set("Cache-Control", "no-store");

  return new Response(upstream.body, {
    status: upstream.status,
    headers: responseHeaders,
  });
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
export const HEAD = proxy;
export const OPTIONS = proxy;
