# iWilignite CodeLab — Frontend

Next.js 15 (App Router) + TypeScript + Tailwind CSS + Monaco Editor
implementation of the VS Code-inspired SDE coding sandbox IDE.

## What it contains

- Top toolbar (task, language, save/run/tests/submit, backend status),
  activity bar, resizable file explorer / task list / settings side panel,
  Monaco editor with tabs, collapsible task instructions panel, resizable
  Terminal / Output / Problems bottom panel, and a status bar.
- Three assessment tasks loaded from the backend, each with its own
  workspace. File create / rename / delete, save, run, test and submit all
  go through the backend REST API — there is no mocked execution.
- Zustand store (`lib/store.ts`), typed API client (`lib/api.ts`), shared
  types (`lib/types.ts`), tree/language utilities (`lib/utils.ts`).
- Keyboard shortcuts: `Ctrl+S` save active file, `Ctrl+Enter` run code,
  `Ctrl+Shift+Enter` run tests, `Ctrl+F` / `Ctrl+H` Monaco find/replace,
  `Ctrl+`` ` toggle bottom panel.
- Editor settings (font size, word wrap, minimap, theme, tab size) persist
  in `localStorage`.
- Authentication + multi-tenancy: `/login`, `/register`, `/verify-email`,
  `/forgot-password`, `/reset-password`; candidate home (`/`) lists
  assigned assessments and opens the IDE at `/ide/[workspaceId]`;
  `/admin` (members/invitations, assessments, submissions/review,
  analytics, audit; role-gated UI, backend-enforced); `/settings`
  (sessions, logout-all, change password). Access tokens live only in
  memory (`lib/auth.ts`); the refresh token is an HttpOnly cookie with
  CSRF double-submit and single-flight refresh-on-401; only the selected
  tenant id is kept in `sessionStorage`. Every API call carries
  `Authorization` + `X-Tenant-Id`.

## Monaco: bundled locally, not from a CDN

`@monaco-editor/react` loads Monaco from a CDN by default. Here
`components/CodeEditor.tsx` hands it the locally installed `monaco-editor`
package via `loader.config({ monaco })` and registers web workers through
`MonacoEnvironment`, so the editor works offline and inside Docker with no
external requests. The component is loaded with `next/dynamic`
(`ssr: false`) because Monaco touches `window` at import time.

## Run locally

Prerequisites: Node.js 20+ and the backend running on port 8000
(see the project root README / `docker compose up`).

```bash
cd frontend
cp .env.example .env.local   # adjust BACKEND_INTERNAL_URL if needed
npm install
npm run dev                  # http://localhost:3000
```

## Environment

| Variable | Default | Meaning |
|---|---|---|
| `BACKEND_INTERNAL_URL` | `http://localhost:8000` | **Server-only** BFF proxy target (`app/api/[...path]/route.ts`). Browser calls same-origin `/api/*`; Next.js forwards server-side. May be a private address; never exposed to the browser. |
| `NEXT_PUBLIC_API_URL` | *(unset)* | Optional direct mode for **same-site** deployments only (app.example.com → api.example.com). Inlined at build time. Leave unset otherwise. |

**Cross-site deployment (Vercel frontend + Render backend):** leave
`NEXT_PUBLIC_API_URL` unset and set `BACKEND_INTERNAL_URL` to the backend
URL on the frontend host. The browser only talks to the frontend origin,
so the HttpOnly refresh cookie is first-party and login/reload/refresh
work without third-party cookies. The CSRF token arrives in login/refresh
response bodies, is kept in memory, and is sent as `X-CSRF-Token`. The
execution worker must be hosted separately — Vercel cannot run it.

## Scripts

```bash
npm run dev         # development server
npm run build       # production build (standalone output)
npm run start       # serve the production build
npm run typecheck   # tsc --noEmit
npm run lint        # ESLint (next/core-web-vitals + typescript)
npm test            # Vitest + React Testing Library (jsdom)
```

## Docker

```bash
docker build -t codelab-frontend \
  -e BACKEND_INTERNAL_URL=http://host.docker.internal:8000 .
docker run --rm -p 3000:3000 codelab-frontend
```

Normally you would use the root `docker-compose.yml`, which builds this
image alongside the backend and execution worker. The image is multi-stage,
runs as a non-root user, exposes port 3000 and defines a health check.

## Tests

`tests/` contains Vitest + React Testing Library suites. Monaco and the API
client are mocked (textarea editor stub, in-memory API fakes) so tests cover
rendering, task selection, explorer create/delete, tab switching, dirty
state + save, run/test/submit workflows, error toasts, the Markdown
renderer, tree building and language detection without a live backend.
