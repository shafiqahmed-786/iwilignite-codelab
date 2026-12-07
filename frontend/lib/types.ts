export type CompletionStatus = "not_started" | "in_progress" | "completed";

export interface Task {
  id: string;
  slug: string;
  title: string;
  difficulty: string;
  language: string;
  description: string;
  requirements: string[];
  acceptance_criteria: string[];
  test_count: number;
  workspace_id: string;
  completion_status: CompletionStatus;
}

export interface TaskDetail extends Task {
  instructions: string;
  starter_files: string[];
}

export interface TaskTestInfo {
  name: string;
  description: string;
}

export interface WorkspaceFile {
  path: string;
  content: string;
  is_directory: boolean;
  updated_at: string | null;
}

export type JobStatus = "completed" | "failed" | "timeout" | "error";

export interface TestCaseResult {
  name: string;
  status: "passed" | "failed" | "skipped" | string;
  message: string | null;
  duration_ms: number | null;
}

export interface TestResults {
  total: number;
  passed: number;
  failed: number;
  skipped: number;
  duration_ms: number;
  tests: TestCaseResult[];
  /** False when worker/backend result validation rejected the results
   *  (fabricated, zero-test, or count/name mismatch). Never completes. */
  valid?: boolean;
  validation_error?: string | null;
}

export interface ExecutionJob {
  id: string;
  workspace_id: string;
  task_id: string;
  mode: string;
  status: JobStatus;
  stdout: string;
  stderr: string;
  exit_code: number | null;
  duration_ms: number;
  created_at: string;
  test_results: TestResults | null;
}

export interface Submission {
  id: string;
  workspace_id: string;
  task_id: string;
  status: "completed" | "incomplete";
  passed: number;
  total: number;
  created_at: string;
  test_results: TestResults | null;
}

export interface Health {
  status: string;
  service: string;
  version: string;
  worker: string;
}

export interface EditorSettings {
  fontSize: number;
  wordWrap: boolean;
  minimap: boolean;
  theme: "vs-dark" | "light" | "hc-black";
  tabSize: number;
}

export interface Toast {
  id: number;
  kind: "success" | "error" | "info";
  message: string;
}

export interface TerminalLine {
  id: number;
  kind: "cmd" | "out" | "err" | "info" | "success";
  text: string;
}

// --- Authentication, tenancy, assessments ---------------------------------
export type Role =
  | "super_admin"
  | "tenant_admin"
  | "assessment_manager"
  | "evaluator"
  | "candidate";

export interface User {
  id: string;
  name: string;
  email: string;
  email_verified: boolean;
  status: string;
  is_super_admin: boolean;
}

export interface Membership {
  tenant_id: string;
  tenant_name: string;
  tenant_slug: string;
  role: Role;
  status: string;
}

export interface AuthResponse {
  access_token: string;
  csrf_token?: string;
  user: User;
  memberships: Membership[];
}

export interface SessionInfo {
  id: string;
  created_at?: string;
  expires_at?: string;
  last_used_at?: string | null;
  user_agent?: string | null;
  ip_address?: string | null;
  current?: boolean;
}

export interface Tenant {
  id: string;
  name: string;
  slug: string;
  status: string;
  plan?: string | null;
  created_at?: string;
}

export interface TenantMember {
  user_id: string;
  name?: string;
  email: string;
  role: Role;
  status: string;
}

export interface Assessment {
  id: string;
  tenant_id?: string;
  title: string;
  task_id: string;
  description?: string | null;
  status?: string;
  starts_at?: string | null;
  deadline?: string | null;
  duration_minutes?: number | null;
  max_attempts?: number | null;
  created_at?: string;
}

export interface Assignment {
  id: string;
  assessment_id: string;
  title: string;
  task_id: string;
  status: string;
  deadline: string | null;
  workspace_id: string;
  completion_status: CompletionStatus;
}

export interface TenantSubmission extends Submission {
  candidate_id?: string;
  candidate_email?: string;
  candidate_name?: string;
  assessment_id?: string;
  review_notes?: string | null;
}

export interface AuditEvent {
  id: string;
  created_at: string;
  actor_id: string | null;
  tenant_id: string | null;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  result: string;
  correlation_id?: string | null;
  metadata?: Record<string, unknown> | null;
}
