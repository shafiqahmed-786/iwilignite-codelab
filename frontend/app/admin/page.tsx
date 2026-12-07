"use client";
import { useCallback, useEffect, useState } from "react";
import { BarChart3, ClipboardList, Loader2, ScrollText, Users } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import {
  AppHeader,
  AppShell,
  FormError,
  RequireAuth,
  inputCls,
  labelCls,
} from "@/components/AuthShell";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/auth";
import type {
  Assessment,
  AuditEvent,
  Role,
  TenantMember,
  TenantSubmission,
} from "@/lib/types";

const ROLES: Role[] = ["candidate", "evaluator", "assessment_manager", "tenant_admin"];
const sectionCls = "card p-5";
const btnCls =
  "shrink-0 rounded bg-ide-accent px-3 py-1.5 text-[12px] font-medium text-white hover:bg-ide-accentHover disabled:opacity-50";

function Admin() {
  const { selectedTenant, hasRole } = useAuth();
  const tenantId = selectedTenant?.tenant_id;
  const canManageMembers = hasRole("tenant_admin");
  const canManageAssessments = hasRole("tenant_admin", "assessment_manager");
  const canReview = hasRole("tenant_admin", "assessment_manager", "evaluator");

  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [members, setMembers] = useState<TenantMember[] | null>(null);
  const [assessments, setAssessments] = useState<Assessment[] | null>(null);
  const [submissions, setSubmissions] = useState<TenantSubmission[] | null>(null);
  const [analytics, setAnalytics] = useState<Record<string, unknown> | null>(null);
  const [audit, setAudit] = useState<AuditEvent[] | null>(null);

  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<Role>("candidate");
  const [title, setTitle] = useState("");
  const [taskId, setTaskId] = useState("task-1");
  const [deadline, setDeadline] = useState("");
  const [assignEmail, setAssignEmail] = useState<Record<string, string>>({});
  const [reviewNotes, setReviewNotes] = useState<Record<string, string>>({});

  const fail = (e: unknown, fallback: string) =>
    setError(e instanceof ApiError ? e.message : fallback);

  const load = useCallback(async () => {
    if (!tenantId) return;
    setError(null);
    const jobs: Array<Promise<void>> = [];
    if (canManageMembers)
      jobs.push(api.listMembers(tenantId).then((r) => setMembers(r.members)));
    if (canManageAssessments || canReview)
      jobs.push(api.listAssessments().then((r) => setAssessments(r.assessments)));
    if (canReview)
      jobs.push(
        api.listTenantSubmissions(tenantId).then((r) => setSubmissions(r.submissions)),
      );
    if (canManageMembers || canManageAssessments) {
      jobs.push(api.tenantAnalytics(tenantId).then(setAnalytics));
      jobs.push(api.listAudit(tenantId).then((r) => setAudit(r.events)));
    }
    const results = await Promise.allSettled(jobs);
    const firstError = results.find((r) => r.status === "rejected");
    if (firstError && firstError.status === "rejected")
      fail(firstError.reason, "Some admin data failed to load");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tenantId]);

  useEffect(() => {
    void load();
  }, [load]);

  if (!selectedTenant) {
    return (
      <div className="flex h-screen flex-col bg-ide-bg">
        <AppHeader />
        <p className="p-6 text-[13px] text-ide-muted">
          Select an organization to administer it.
        </p>
      </div>
    );
  }

  const invite = async (e: React.FormEvent) => {
    e.preventDefault();
    setNotice(null);
    try {
      const res = await api.inviteMember(tenantId!, inviteEmail.trim(), inviteRole);
      setNotice(
        res.invitation_token
          ? `Invitation created. Dev token: ${res.invitation_token}`
          : `Invitation sent to ${inviteEmail}.`,
      );
      setInviteEmail("");
      await load();
    } catch (err) {
      fail(err, "Invitation failed");
    }
  };

  const createAssessment = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api.createAssessment({
        title: title.trim(),
        task_id: taskId,
        deadline: deadline ? new Date(deadline).toISOString() : null,
      });
      setTitle("");
      setDeadline("");
      setNotice("Assessment created.");
      await load();
    } catch (err) {
      fail(err, "Could not create assessment");
    }
  };

  const assign = async (assessmentId: string) => {
    const email = (assignEmail[assessmentId] || "").trim();
    if (!email) return;
    try {
      await api.assignAssessment(assessmentId, email);
      setNotice(`Assigned to ${email}.`);
      setAssignEmail((s) => ({ ...s, [assessmentId]: "" }));
    } catch (err) {
      fail(err, "Assignment failed");
    }
  };

  const review = async (submissionId: string) => {
    try {
      await api.reviewSubmission(submissionId, reviewNotes[submissionId] || "");
      setNotice("Review notes saved.");
      await load();
    } catch (err) {
      fail(err, "Review failed");
    }
  };

  return (
    <AppShell crumbs={["Administration"]}>
        <div className="page-wrap flex flex-col gap-4">
          <div>
            <p className="font-mono text-2xs text-ide-faint">
              {selectedTenant.tenant_slug} / admin · {selectedTenant.role}
            </p>
            <h1 className="page-title mt-1">
              {selectedTenant.tenant_name} administration
            </h1>
            <p className="mt-1 text-[12px] text-ide-faint">
              UI visibility follows your role; the backend enforces every
              permission and tenant boundary regardless.
            </p>
          </div>
          <div className="stat-grid">
            {[
              ["Members", members?.length ?? "—", "in this organization"],
              ["Assessments", assessments?.length ?? "—", "created"],
              ["Submissions", submissions?.length ?? "—", "received"],
              ["Audit events", audit?.length ?? "—", "recent"],
            ].map(([label, value, sub]) => (
              <div key={label as string} className="stat-card">
                <p className="stat-label">{label}</p>
                <p className="stat-value">{value}</p>
                <p className="stat-sub">{sub}</p>
              </div>
            ))}
          </div>
          <FormError message={error} />
          {notice && (
            <p className="break-all rounded border border-ide-border bg-ide-editor px-3 py-2 font-mono text-2xs text-ide-muted">
              {notice}
            </p>
          )}

          {analytics && (
            <section className={sectionCls}>
              <h2 className="flex items-center gap-2 text-[14px] font-semibold text-ide-heading">
                <BarChart3 size={15} /> Tenant analytics
              </h2>
              <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
                {Object.entries(analytics)
                  .filter(([, v]) => typeof v === "number" || typeof v === "string")
                  .slice(0, 8)
                  .map(([k, v]) => (
                    <div key={k} className="rounded border border-ide-border bg-ide-elevated/60 px-3 py-2">
                      <dt className="font-mono text-2xs text-ide-faint">{k}</dt>
                      <dd className="text-[16px] font-semibold text-ide-heading">{String(v)}</dd>
                    </div>
                  ))}
              </dl>
            </section>
          )}

          {canManageMembers && (
            <section className={sectionCls}>
              <h2 className="flex items-center gap-2 text-[14px] font-semibold text-ide-heading">
                <Users size={15} /> Members & invitations
              </h2>
              {members === null ? (
                <p className="mt-3 flex items-center gap-2 text-[13px] text-ide-muted">
                  <Loader2 size={14} className="animate-spin" /> Loading members…
                </p>
              ) : (
                <ul className="mt-3 flex flex-col divide-y divide-ide-border">
                  {members.map((m) => (
                    <li key={m.user_id} className="flex items-center gap-3 py-2 text-[12px]">
                      <span className="flex-1 truncate text-ide-text">
                        {m.name ? `${m.name} · ` : ""}{m.email}
                      </span>
                      <span className="font-mono text-2xs text-ide-faint">{m.role}</span>
                      <span className="text-ide-muted">{m.status}</span>
                    </li>
                  ))}
                </ul>
              )}
              <form onSubmit={invite} className="mt-4 flex flex-wrap gap-2">
                <input aria-label="Invite email" type="email" required placeholder="candidate@example.com"
                  className={`${inputCls} min-w-52 flex-1`} value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)} />
                <select aria-label="Invite role" value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value as Role)}
                  className="rounded border border-ide-border bg-ide-editor px-2 py-2 text-[12px] text-ide-text">
                  {ROLES.map((r) => (
                    <option key={r} value={r}>{r}</option>
                  ))}
                </select>
                <button className={btnCls}>Invite</button>
              </form>
            </section>
          )}

          {canManageAssessments && (
            <section className={sectionCls}>
              <h2 className="flex items-center gap-2 text-[14px] font-semibold text-ide-heading">
                <ClipboardList size={15} /> Assessments
              </h2>
              <form onSubmit={createAssessment} className="mt-3 grid gap-3 sm:grid-cols-3">
                <div>
                  <label htmlFor="a-title" className={labelCls}>Title</label>
                  <input id="a-title" required className={inputCls} value={title}
                    onChange={(e) => setTitle(e.target.value)} />
                </div>
                <div>
                  <label htmlFor="a-task" className={labelCls}>Task template</label>
                  <select id="a-task" value={taskId} onChange={(e) => setTaskId(e.target.value)}
                    className="w-full rounded border border-ide-border bg-ide-editor px-2 py-2 text-[12px] text-ide-text">
                    <option value="task-1">task-1 — Debug Task Management Service</option>
                    <option value="task-2">task-2 — Smart Task Search</option>
                    <option value="task-3">task-3 — Notes REST API</option>
                  </select>
                </div>
                <div>
                  <label htmlFor="a-deadline" className={labelCls}>Deadline</label>
                  <input id="a-deadline" type="datetime-local" className={inputCls}
                    value={deadline} onChange={(e) => setDeadline(e.target.value)} />
                </div>
                <button className={`${btnCls} sm:col-span-3`}>Create assessment</button>
              </form>
              <ul className="mt-4 flex flex-col divide-y divide-ide-border">
                {(assessments ?? []).map((a) => (
                  <li key={a.id} className="flex flex-wrap items-center gap-2 py-2.5 text-[12px]">
                    <div className="min-w-40 flex-1">
                      <p className="text-[13px] font-medium text-ide-heading">{a.title}</p>
                      <p className="font-mono text-2xs text-ide-faint">
                        {a.task_id}
                        {a.deadline ? ` · due ${new Date(a.deadline).toLocaleString()}` : ""}
                        {a.status ? ` · ${a.status}` : ""}
                      </p>
                    </div>
                    <input aria-label={`Assign ${a.title} to email`} type="email"
                      placeholder="candidate@example.com"
                      className={`${inputCls} w-52`}
                      value={assignEmail[a.id] || ""}
                      onChange={(e) =>
                        setAssignEmail((s) => ({ ...s, [a.id]: e.target.value }))} />
                    <button className={btnCls} onClick={() => void assign(a.id)}>
                      Assign
                    </button>
                  </li>
                ))}
              </ul>
              {assessments !== null && assessments.length === 0 && (
                <p className="mt-2 text-[12px] text-ide-muted">No assessments yet.</p>
              )}
            </section>
          )}

          {canReview && (
            <section className={sectionCls}>
              <h2 className="flex items-center gap-2 text-[14px] font-semibold text-ide-heading">
                <ClipboardList size={15} /> Submissions & review
              </h2>
              {submissions === null ? (
                <p className="mt-3 flex items-center gap-2 text-[13px] text-ide-muted">
                  <Loader2 size={14} className="animate-spin" /> Loading submissions…
                </p>
              ) : submissions.length === 0 ? (
                <p className="mt-3 text-[13px] text-ide-muted">No submissions yet.</p>
              ) : (
                <ul className="mt-3 flex flex-col divide-y divide-ide-border">
                  {submissions.map((s) => (
                    <li key={s.id} className="py-3 text-[12px]">
                      <p className="text-[13px] font-medium text-ide-heading">
                        {s.candidate_name || s.candidate_email || s.candidate_id || "candidate"}
                        {" · "}
                        <span className={s.status === "completed" ? "text-ide-success" : "text-ide-warning"}>
                          {s.status} {s.passed}/{s.total}
                        </span>
                      </p>
                      <p className="font-mono text-2xs text-ide-faint">
                        {s.task_id} · {new Date(s.created_at).toLocaleString()} · {s.id.slice(0, 12)}…
                      </p>
                      {s.review_notes && (
                        <p className="mt-1 text-ide-muted">Review: {s.review_notes}</p>
                      )}
                      <div className="mt-2 flex gap-2">
                        <input aria-label={`Review notes for submission ${s.id}`}
                          placeholder="Evaluation notes"
                          className={`${inputCls} flex-1`}
                          value={reviewNotes[s.id] || ""}
                          onChange={(e) =>
                            setReviewNotes((n) => ({ ...n, [s.id]: e.target.value }))} />
                        <button className={btnCls} onClick={() => void review(s.id)}>
                          Save review
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          {audit && (
            <section className={sectionCls}>
              <h2 className="flex items-center gap-2 text-[14px] font-semibold text-ide-heading">
                <ScrollText size={15} /> Audit events
              </h2>
              <ul className="mt-3 flex max-h-72 flex-col divide-y divide-ide-border overflow-y-auto">
                {audit.map((ev) => (
                  <li key={ev.id} className="flex flex-wrap gap-x-3 py-1.5 font-mono text-2xs text-ide-muted">
                    <span>{new Date(ev.created_at).toLocaleString()}</span>
                    <span className="text-ide-text">{ev.action}</span>
                    <span>{ev.result}</span>
                    {ev.resource_type && <span>{ev.resource_type}:{ev.resource_id?.slice(0, 8)}</span>}
                  </li>
                ))}
              </ul>
              {audit.length === 0 && (
                <p className="mt-2 text-[12px] text-ide-muted">No audit events yet.</p>
              )}
            </section>
          )}
        </div>
    </AppShell>
  );
}

export default function AdminPage() {
  return (
    <RequireAuth roles={["tenant_admin", "assessment_manager", "evaluator"]}>
      <Admin />
    </RequireAuth>
  );
}
