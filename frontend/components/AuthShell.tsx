"use client";
import Link from "next/link";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { Building2, ChevronRight, ClipboardList, Loader2, LogOut, Settings, Shield } from "lucide-react";
import { usePathname } from "next/navigation";
import { useAuth } from "./AuthProvider";
import ThemeToggle from "./ThemeToggle";
import type { Role } from "@/lib/types";

/** Application shell for authentication screens with Light/Dark theme support. */
export function AuthShell({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex min-h-screen overflow-y-auto bg-ide-bg text-ide-text">
      <aside className="hidden w-[42%] flex-col justify-between border-r border-ide-border bg-ide-sidebar px-10 py-10 lg:flex">
        <div className="flex items-center justify-between gap-3">
          <p className="text-[15px] font-semibold text-ide-heading">
            iWilignite <span className="text-ide-link">CodeLab</span>
          </p>
          <ThemeToggle />
        </div>
        <div>
          <h2 className="max-w-md text-[28px] font-semibold leading-tight tracking-tight text-ide-heading">
            Enterprise SDE assessments, in a real coding workspace.
          </h2>
          <p className="mt-3 max-w-md text-[13px] leading-relaxed text-ide-muted">
            Isolated candidate workspaces, trusted test evaluation and
            tenant-scoped administration — edit, run, test and submit
            without leaving the browser.
          </p>
        </div>
        <p className="text-[12px] text-ide-faint">
          Candidate code runs in isolated runtimes, never in the grading harness.
        </p>
      </aside>
      <main className="flex flex-1 items-center justify-center px-4 py-8">
        <div className="card w-full max-w-sm p-6 shadow-lg">
          <div className="mb-4 flex items-center justify-between gap-2 lg:hidden">
            <p className="text-[14px] font-semibold text-ide-heading">
              iWilignite <span className="text-ide-link">CodeLab</span>
            </p>
            <ThemeToggle compact />
          </div>
          <h1 className="text-[20px] font-semibold tracking-tight text-ide-heading">{title}</h1>
          {subtitle && (
            <p className="mt-1 text-[13px] leading-relaxed text-ide-muted">{subtitle}</p>
          )}
          <div className="mt-5">{children}</div>
        </div>
      </main>
    </div>
  );
}

export const inputCls =
  "w-full rounded-md border border-ide-border bg-ide-editor px-3 py-2 text-[13px] text-ide-text placeholder:text-ide-faint focus:border-ide-link focus:outline-none focus:ring-2 focus:ring-ide-link/25";
export const labelCls = "mb-1.5 block text-[12px] font-medium text-ide-muted";
export const primaryBtnCls =
  "flex w-full items-center justify-center gap-2 rounded-md bg-ide-accent px-4 py-2.5 text-[13px] font-medium text-white shadow-sm transition-colors hover:bg-ide-accentHover disabled:cursor-not-allowed disabled:opacity-50";
export const ghostBtnCls =
  "flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-[12px] text-ide-muted transition-colors hover:bg-ide-hover hover:text-ide-heading";

export function FormError({ message }: { message: string | null }) {
  if (!message) return null;
  return (
    <p role="alert" className="rounded border border-ide-error/40 bg-ide-error/10 px-3 py-2 text-[12px] text-ide-error">
      {message}
    </p>
  );
}

export function TenantSelector() {
  const { memberships, selectedTenant, selectTenant } = useAuth();
  const active = memberships.filter((m) => m.status === "active");
  if (active.length === 0) return null;
  if (active.length === 1) {
    return (
      <span className="flex items-center gap-1.5 text-[12px] text-ide-muted">
        <Building2 size={13} /> {active[0].tenant_name}
        <span className="font-mono text-2xs text-ide-faint">({active[0].role})</span>
      </span>
    );
  }
  return (
    <label className="flex items-center gap-1.5 text-[12px] text-ide-muted">
      <Building2 size={13} />
      <span className="sr-only">Select organization</span>
      <select
        aria-label="Select organization"
        value={selectedTenant?.tenant_id ?? ""}
        onChange={(e) => selectTenant(e.target.value)}
        className="rounded border border-ide-border bg-ide-editor px-2 py-1 text-[12px] text-ide-text"
      >
        {active.map((m) => (
          <option key={m.tenant_id} value={m.tenant_id}>
            {m.tenant_name} ({m.role})
          </option>
        ))}
      </select>
    </label>
  );
}

export function AppHeader() {
  const { user, logout, hasRole } = useAuth();
  const router = useRouter();
  const canAdmin = hasRole("tenant_admin", "assessment_manager", "evaluator");
  return (
    <header className="flex h-12 shrink-0 items-center gap-3 border-b border-ide-border bg-ide-surface/95 px-4 backdrop-blur">
      <Link href="/" className="font-mono text-[13px] font-semibold text-ide-heading">
        iWilignite <span className="text-ide-link">CodeLab</span>
      </Link>
      <TenantSelector />
      <div className="ml-auto flex items-center gap-1.5">
        <ThemeToggle compact />
        {canAdmin && (
          <Link href="/admin" className={ghostBtnCls}>
            <Shield size={13} /> Admin
          </Link>
        )}
        <Link href="/settings" className={ghostBtnCls}>
          <Settings size={13} /> Settings
        </Link>
        <span className="hidden px-2 text-[12px] text-ide-faint sm:inline">{user?.email}</span>
        <button
          className={ghostBtnCls}
          onClick={() => void logout().then(() => router.push("/login"))}
        >
          <LogOut size={13} /> Log out
        </button>
      </div>
    </header>
  );
}

/**
 * Route protection (UX only — the backend enforces authorization on
 * every request). Redirects to /login when unauthenticated; shows an
 * unauthorized state when the selected-tenant role is insufficient.
 */
export function RequireAuth({
  roles,
  children,
}: {
  roles?: Role[];
  children: React.ReactNode;
}) {
  const { user, loading, hasRole, selectedTenant } = useAuth();
  const router = useRouter();
  useEffect(() => {
    if (!loading && !user) router.replace("/login");
  }, [loading, user, router]);
  if (loading || !user) {
    return (
      <div className="flex h-screen flex-col items-center justify-center gap-3 bg-ide-bg">
        <Loader2 size={28} className="animate-spin text-ide-link" />
        <p className="text-[13px] text-ide-muted">Restoring session…</p>
      </div>
    );
  }
  if (roles && !hasRole(...roles)) {
    return (
      <div className="flex h-screen flex-col bg-ide-bg">
        <AppHeader />
        <div className="flex flex-1 flex-col items-center justify-center gap-2 px-6 text-center">
          <Shield size={36} className="text-ide-warning" />
          <h1 className="text-[16px] font-semibold text-ide-heading">Not authorized</h1>
          <p className="max-w-md text-[13px] text-ide-muted">
            Your role{selectedTenant ? ` (${selectedTenant.role})` : ""} in the
            selected organization does not permit this page. Switch
            organization above if you belong to another one.
          </p>
          <Link href="/" className="mt-2 text-[13px] text-ide-link hover:underline">
            Back to your assessments
          </Link>
        </div>
      </div>
    );
  }
  return <>{children}</>;
}

/** SaaS shell: left sidebar + top nav + breadcrumbs (non-IDE pages). */
export function AppShell({ crumbs, children }: {
  crumbs: string[]; children: React.ReactNode;
}) {
  const { user, logout, hasRole, selectedTenant } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const canAdmin = hasRole("tenant_admin", "assessment_manager", "evaluator");
  const item = (href: string, label: string, Icon: typeof ClipboardList) => (
    <Link key={href} href={href}
      className={`nav-item ${pathname === href ? "nav-item-active" : ""}`}
      aria-current={pathname === href ? "page" : undefined}>
      <Icon size={16} /> {label}
    </Link>
  );
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <Link href="/" className="sidebar-brand">
          iWilignite <span className="text-ide-link">CodeLab</span>
        </Link>
        <nav className="sidebar-nav" aria-label="Primary">
          {item("/", "Assessments", ClipboardList)}
          {canAdmin && item("/admin", "Administration", Shield)}
          {item("/settings", "Settings", Settings)}
        </nav>
        <div className="sidebar-footer">
          <TenantSelector />
          <p className="mt-2 truncate">{user?.email}</p>
          {selectedTenant && <p className="capitalize">{selectedTenant.role.replace("_", " ")}</p>}
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="topnav">
          <nav className="breadcrumbs" aria-label="Breadcrumb">
            <Link href="/">CodeLab</Link>
            {crumbs.map((c) => (
              <span key={c} className="flex items-center gap-1.5">
                <ChevronRight size={12} /> <span className="text-ide-muted">{c}</span>
              </span>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <ThemeToggle />
            <span className="avatar" aria-hidden>{user?.name?.[0] ?? "?"}</span>
            <button className={ghostBtnCls}
              onClick={() => void logout().then(() => router.push("/login"))}>
              <LogOut size={13} /> Log out
            </button>
          </div>
        </header>
        <main className="min-h-0 flex-1 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}
