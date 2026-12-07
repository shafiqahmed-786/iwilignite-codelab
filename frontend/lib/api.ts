import { authedRequest, sensitiveRequest } from "./auth";
import type {
  Assessment,
  Assignment,
  AuditEvent,
  ExecutionJob,
  Health,
  Role,
  SessionInfo,
  Submission,
  Task,
  TaskDetail,
  TaskTestInfo,
  Tenant,
  TenantMember,
  TenantSubmission,
  WorkspaceFile,
} from "./types";

export { API_URL, ApiError } from "./auth";

/**
 * All IDE/tenant API calls go through authedRequest: Authorization +
 * X-Tenant-Id headers attached, cookies included, one refresh-and-retry
 * on 401 (single-flight refresh in lib/auth.ts).
 */
const request = authedRequest;

const enc = encodeURIComponent;

export const api = {
  health: () => request<Health>("/api/health"),
  listTasks: () => request<{ tasks: Task[] }>("/api/tasks"),
  getTask: (id: string) => request<TaskDetail>(`/api/tasks/${enc(id)}`),
  getTaskTests: (id: string) =>
    request<{ task_id: string; test_count: number; tests: TaskTestInfo[] }>(
      `/api/tasks/${enc(id)}/tests`,
    ),
  listFiles: (workspaceId: string) =>
    request<{ workspace_id: string; files: WorkspaceFile[] }>(
      `/api/workspaces/${enc(workspaceId)}/files`,
    ),
  saveFile: (workspaceId: string, path: string, content: string) =>
    request<WorkspaceFile>(`/api/workspaces/${enc(workspaceId)}/files`, {
      method: "PUT",
      body: JSON.stringify({ path, content }),
    }),
  createFile: (
    workspaceId: string,
    path: string,
    content = "",
    isDirectory = false,
  ) =>
    request<WorkspaceFile>(`/api/workspaces/${enc(workspaceId)}/files`, {
      method: "POST",
      body: JSON.stringify({ path, content, is_directory: isDirectory }),
    }),
  renameFile: (workspaceId: string, path: string, newPath: string) =>
    request<WorkspaceFile>(`/api/workspaces/${enc(workspaceId)}/files`, {
      method: "PATCH",
      body: JSON.stringify({ path, new_path: newPath }),
    }),
  deleteFile: (workspaceId: string, path: string) =>
    request<{ deleted: string }>(
      `/api/workspaces/${enc(workspaceId)}/files?path=${enc(path)}`,
      { method: "DELETE" },
    ),
  resetWorkspace: (workspaceId: string) =>
    request<{ workspace_id: string; files: WorkspaceFile[] }>(
      `/api/workspaces/${enc(workspaceId)}/reset`,
      { method: "POST" },
    ),
  runCode: (workspaceId: string, entrypoint: string) =>
    request<ExecutionJob>("/api/execution/run", {
      method: "POST",
      body: JSON.stringify({ workspace_id: workspaceId, entrypoint }),
    }),
  runTests: (workspaceId: string) =>
    request<ExecutionJob>("/api/execution/test", {
      method: "POST",
      body: JSON.stringify({ workspace_id: workspaceId }),
    }),
  submit: (workspaceId: string) =>
    request<Submission>("/api/submissions", {
      method: "POST",
      body: JSON.stringify({ workspace_id: workspaceId }),
    }),

  // --- Tenants & membership -------------------------------------------------
  listTenants: () => request<{ tenants: Tenant[] }>("/api/tenants"),
  createTenant: (name: string, slug: string) =>
    request<Tenant>("/api/tenants", {
      method: "POST",
      body: JSON.stringify({ name, slug }),
    }),
  listMembers: (tenantId: string) =>
    request<{ members: TenantMember[] }>(
      `/api/tenants/${enc(tenantId)}/members`,
    ),
  inviteMember: (tenantId: string, email: string, role: Role) =>
    request<{ invitation_token?: string }>(
      `/api/tenants/${enc(tenantId)}/invitations`,
      { method: "POST", body: JSON.stringify({ email, role }) },
    ),
  acceptInvitation: (token: string) =>
    request<{ tenant: { id: string; name: string; slug: string; status: string }; role: string }>(
      "/api/invitations/accept",
      {
        method: "POST",
        body: JSON.stringify({ token }),
      },
    ),

  // --- Assessments & assignments --------------------------------------------
  listAssessments: () =>
    request<{ assessments: Assessment[] }>("/api/assessments"),
  createAssessment: (body: Partial<Assessment> & { title: string; task_id: string }) =>
    request<Assessment>("/api/assessments", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateAssessment: (id: string, body: Partial<Assessment>) =>
    request<Assessment>(`/api/assessments/${enc(id)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  assignAssessment: (id: string, email: string) =>
    request(`/api/assessments/${enc(id)}/assign`, {
      method: "POST",
      body: JSON.stringify({ email }),
    }),
  listAssignments: () =>
    request<{ assignments: Assignment[] }>("/api/assignments"),

  // --- Review, analytics, audit ----------------------------------------------
  listTenantSubmissions: (tenantId: string) =>
    request<{ submissions: TenantSubmission[] }>(
      `/api/tenants/${enc(tenantId)}/submissions`,
    ),
  reviewSubmission: (id: string, notes: string) =>
    request(`/api/submissions/${enc(id)}/review`, {
      method: "POST",
      body: JSON.stringify({ notes }),
    }),
  tenantAnalytics: (tenantId: string) =>
    request<Record<string, unknown>>(
      `/api/tenants/${enc(tenantId)}/analytics`,
    ),
  listAudit: (tenantId: string) =>
    request<{ events: AuditEvent[] }>(
      `/api/audit?tenant_id=${enc(tenantId)}`,
    ),

  // --- Sessions ----------------------------------------------------------------
  listSessions: () =>
    request<{ sessions: SessionInfo[] }>("/api/auth/sessions"),
  revokeSession: (id: string) =>
    sensitiveRequest(`/api/auth/sessions/${enc(id)}`, { method: "DELETE" }),
};
