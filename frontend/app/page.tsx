"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  CalendarClock,
  CheckCircle2,
  CircleDashed,
  Code2,
  PlayCircle,
} from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { AppShell, FormError, RequireAuth, inputCls, labelCls } from "@/components/AuthShell";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/auth";
import type { Assignment } from "@/lib/types";

/**
 * Candidate home: assigned assessments in an editor-like list (the IDE
 * remains the primary interface once an assignment is opened).
 */
function CandidateHome() {
  const { user, memberships, selectedTenant, refreshMe } = useAuth();
  const [assignments, setAssignments] = useState<Assignment[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [inviteToken, setInviteToken] = useState("");
  const [inviteMsg, setInviteMsg] = useState<string | null>(null);
  const [orgName, setOrgName] = useState("");
  const [orgSlug, setOrgSlug] = useState("");

  const load = useCallback(async () => {
    if (!selectedTenant) {
      setAssignments([]);
      return;
    }
    setAssignments(null);
    setError(null);
    try {
      const res = await api.listAssignments();
      setAssignments(res.assignments);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to load assignments");
      setAssignments([]);
    }
  }, [selectedTenant]);

  useEffect(() => {
    void load();
  }, [load]);

  const acceptInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    setInviteMsg(null);
    try {
      await api.acceptInvitation(inviteToken.trim());
      await refreshMe();
      setInviteMsg("Invitation accepted — your organization now appears above.");
      setInviteToken("");
    } catch (err) {
      setInviteMsg(err instanceof ApiError ? err.message : "Could not accept invitation");
    }
  };

  const createOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    setInviteMsg(null);
    try {
      await api.createTenant(orgName.trim(), orgSlug.trim());
      await refreshMe();
      setInviteMsg("Organization created — you are its tenant administrator.");
      setOrgName("");
      setOrgSlug("");
    } catch (err) {
      setInviteMsg(err instanceof ApiError ? err.message : "Could not create organization");
    }
  };

  return (
    <AppShell crumbs={["Assessments"]}>
        <div className="page-wrap">
          <p className="font-mono text-2xs text-ide-faint">
            {selectedTenant
              ? `${selectedTenant.tenant_slug} / assignments`
              : "no organization selected"}
          </p>
          <h1 className="page-title mt-1">
            Your assessments{user ? `, ${user.name.split(" ")[0]}` : ""}
          </h1>
          {assignments && assignments.length > 0 && (
            <div className="stat-grid mt-6">
              {[
                ["Assigned", assignments.length, "in this organization"],
                ["In progress", assignments.filter((a) => a.completion_status === "in_progress").length, "workspaces opened"],
                ["Completed", assignments.filter((a) => a.completion_status === "completed").length, "trusted tests passed"],
                ["Completion", `${Math.round((assignments.filter((a) => a.completion_status === "completed").length / assignments.length) * 100)}%`, "of assigned assessments"],
              ].map(([label, value, sub]) => (
                <div key={label as string} className="stat-card">
                  <p className="stat-label">{label}</p>
                  <p className="stat-value">{value}</p>
                  <p className="stat-sub">{sub}</p>
                </div>
              ))}
            </div>
          )}

          <FormError message={error} />

          {memberships.length === 0 && (
            <section className="mt-5 card p-5">
              <h2 className="text-[14px] font-semibold text-ide-heading">
                You are not in an organization yet
              </h2>
              <p className="mt-1 text-[13px] leading-relaxed text-ide-muted">
                Accept an invitation from your hiring organization, or create
                your own organization to administer assessments.
              </p>
              <form onSubmit={acceptInvite} className="mt-4 flex gap-2">
                <input aria-label="Invitation token" placeholder="Invitation token"
                  className={inputCls} value={inviteToken}
                  onChange={(e) => setInviteToken(e.target.value)} required />
                <button className="shrink-0 rounded bg-ide-accent px-4 text-[13px] font-medium text-white hover:bg-ide-accentHover">
                  Accept
                </button>
              </form>
              <form onSubmit={createOrg} className="mt-4 grid gap-3 sm:grid-cols-2">
                <div>
                  <label htmlFor="org-name" className={labelCls}>Organization name</label>
                  <input id="org-name" className={inputCls} value={orgName}
                    onChange={(e) => setOrgName(e.target.value)} required />
                </div>
                <div>
                  <label htmlFor="org-slug" className={labelCls}>Slug</label>
                  <input id="org-slug" className={inputCls} value={orgSlug}
                    placeholder="acme-hiring"
                    onChange={(e) => setOrgSlug(e.target.value)} required />
                </div>
                <button className="btn-secondary sm:col-span-2">
                  Create organization
                </button>
              </form>
              {inviteMsg && <p className="mt-3 text-[12px] text-ide-muted">{inviteMsg}</p>}
            </section>
          )}

          {selectedTenant && assignments === null && (
            <div className="mt-6 flex flex-col gap-2" aria-label="Loading assignments">
              {[0, 1, 2].map((i) => <div key={i} className="skeleton h-[68px]" />)}
            </div>
          )}

          {selectedTenant && assignments !== null && assignments.length === 0 && !error && (
            <div className="empty-state mt-6">
              <CircleDashed size={28} className="text-ide-faint" />
              <p className="text-[14px] font-medium text-ide-heading">No assessments yet</p>
              <p className="max-w-md text-[13px] leading-relaxed text-ide-muted">
                No assessments assigned in {selectedTenant.tenant_name} yet.
                When an administrator assigns one, it will appear here with
                its deadline and your isolated workspace.
              </p>
            </div>
          )}

          <h2 className="section-title mt-8">Assigned assessments</h2>
          <ul className="mt-3 grid gap-3 lg:grid-cols-2">
            {(assignments ?? []).map((a) => (
              <li key={a.id}
                className="card card-hover flex items-center gap-3 px-4 py-3.5">
                {a.completion_status === "completed" ? (
                  <CheckCircle2 size={18} className="shrink-0 text-ide-success" />
                ) : a.completion_status === "in_progress" ? (
                  <PlayCircle size={18} className="shrink-0 text-ide-link" />
                ) : (
                  <CircleDashed size={18} className="shrink-0 text-ide-faint" />
                )}
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[14px] font-medium text-ide-heading">{a.title}</p>
                  <p className="mt-0.5 flex flex-wrap items-center gap-x-3 text-[12px] text-ide-muted">
                    <span className="font-mono text-2xs">{a.task_id}</span>
                    <span className={a.completion_status === "completed"
                      ? "badge badge-success"
                      : a.completion_status === "in_progress"
                        ? "badge badge-progress" : "badge badge-neutral"}>
                      {a.completion_status.replace("_", " ")}
                    </span>
                    {a.deadline && (
                      <span className="flex items-center gap-1">
                        <CalendarClock size={12} />
                        due {new Date(a.deadline).toLocaleString()}
                      </span>
                    )}
                  </p>
                </div>
                <Link
                  href={`/ide/${encodeURIComponent(a.workspace_id)}?task=${encodeURIComponent(a.task_id)}`}
                  className="flex shrink-0 items-center gap-1.5 rounded bg-ide-accent px-3 py-1.5 text-[12px] font-medium text-white hover:bg-ide-accentHover"
                >
                  <Code2 size={13} />
                  {a.completion_status === "not_started" ? "Start" : "Open IDE"}
                </Link>
              </li>
            ))}
          </ul>

          {memberships.length > 0 && (
            <form onSubmit={acceptInvite} className="mt-6 flex gap-2">
              <input aria-label="Invitation token" placeholder="Have another invitation token?"
                className={inputCls} value={inviteToken}
                onChange={(e) => setInviteToken(e.target.value)} />
              <button className="btn-secondary shrink-0">
                Accept
              </button>
            </form>
          )}
          {inviteMsg && memberships.length > 0 && (
            <p className="mt-2 text-[12px] text-ide-muted">{inviteMsg}</p>
          )}
        </div>
    </AppShell>
  );
}

export default function HomePage() {
  return (
    <RequireAuth>
      <CandidateHome />
    </RequireAuth>
  );
}
