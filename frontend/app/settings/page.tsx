"use client";
import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Check, Loader2, MonitorSmartphone, Moon, Palette, Sun, Trash2 } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { useTheme } from "@/components/ThemeProvider";
import {
  AppShell,
  FormError,
  RequireAuth,
  inputCls,
  labelCls,
  primaryBtnCls,
} from "@/components/AuthShell";
import { api } from "@/lib/api";
import { ApiError, authApi } from "@/lib/auth";
import type { SessionInfo } from "@/lib/types";

function Settings() {
  const { user, logoutAll } = useAuth();
  const { theme, setTheme } = useTheme();
  const router = useRouter();
  const [sessions, setSessions] = useState<SessionInfo[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [currentPw, setCurrentPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [pwMsg, setPwMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.listSessions();
      setSessions(res.sessions ?? []);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Failed to load sessions");
      setSessions([]);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const revoke = async (id: string) => {
    try {
      await api.revokeSession(id);
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not revoke session");
    }
  };

  const changePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setPwMsg(null);
    try {
      await authApi.changePassword(currentPw, newPw);
      setPwMsg("Password changed. Other sessions may have been revoked.");
      setCurrentPw("");
      setNewPw("");
    } catch (err) {
      setPwMsg(err instanceof ApiError ? err.message : "Password change failed");
    }
  };

  return (
    <AppShell crumbs={["Settings"]}>
        <div className="page-wrap max-w-3xl">
          <h1 className="page-title">Settings</h1>
          <p className="mt-1 text-[13px] text-ide-muted">
            {user?.name} · {user?.email}
            {user?.email_verified ? " · verified" : " · email not verified"}
          </p>
          <FormError message={error} />

          <section className="mt-6 card p-5" aria-labelledby="appearance-heading">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="appearance-heading" className="flex items-center gap-2 text-[14px] font-semibold text-ide-heading">
                <Palette size={15} /> Appearance
              </h2>
              <span className="badge badge-neutral capitalize" data-testid="current-theme-label">
                Current theme: {theme}
              </span>
            </div>
            <p className="mt-1 text-[13px] text-ide-muted">
              Choose how iWilignite CodeLab and the coding editor look. Your preference is saved automatically.
            </p>
            <div className="mt-4 grid gap-3 sm:grid-cols-2" role="radiogroup" aria-label="Theme selection">
              <button
                type="button"
                role="radio"
                aria-checked={theme === "light"}
                onClick={() => setTheme("light")}
                data-testid="settings-theme-light"
                className={`flex items-start justify-between gap-3 rounded-lg border p-3.5 text-left transition-colors ${
                  theme === "light"
                    ? "border-ide-accent bg-ide-selected/50 ring-1 ring-ide-accent"
                    : "border-ide-border bg-ide-bg/50 hover:bg-ide-hover/50"
                }`}
              >
                <div className="flex items-start gap-2.5">
                  <Sun size={16} className="mt-0.5 shrink-0 text-ide-warning" aria-hidden="true" />
                  <div>
                    <p className="text-[13px] font-medium text-ide-heading">Light Mode</p>
                    <p className="mt-0.5 text-[12px] text-ide-muted">
                      Clean off-white workspace and light Monaco editor (Default).
                    </p>
                  </div>
                </div>
                {theme === "light" && <Check size={15} className="shrink-0 text-ide-link" aria-hidden="true" />}
              </button>

              <button
                type="button"
                role="radio"
                aria-checked={theme === "dark"}
                onClick={() => setTheme("dark")}
                data-testid="settings-theme-dark"
                className={`flex items-start justify-between gap-3 rounded-lg border p-3.5 text-left transition-colors ${
                  theme === "dark"
                    ? "border-ide-accent bg-ide-selected/50 ring-1 ring-ide-accent"
                    : "border-ide-border bg-ide-bg/50 hover:bg-ide-hover/50"
                }`}
              >
                <div className="flex items-start gap-2.5">
                  <Moon size={16} className="mt-0.5 shrink-0 text-ide-link" aria-hidden="true" />
                  <div>
                    <p className="text-[13px] font-medium text-ide-heading">Dark Mode</p>
                    <p className="mt-0.5 text-[12px] text-ide-muted">
                      Deep charcoal panels with VS Code dark syntax highlighting.
                    </p>
                  </div>
                </div>
                {theme === "dark" && <Check size={15} className="shrink-0 text-ide-link" aria-hidden="true" />}
              </button>
            </div>
          </section>

          <section className="mt-4 card p-5">
            <h2 className="flex items-center gap-2 text-[14px] font-semibold text-ide-heading">
              <MonitorSmartphone size={15} /> Active sessions
            </h2>
            {sessions === null ? (
              <p className="mt-3 flex items-center gap-2 text-[13px] text-ide-muted">
                <Loader2 size={14} className="animate-spin" /> Loading sessions…
              </p>
            ) : sessions.length === 0 ? (
              <p className="mt-3 text-[13px] text-ide-muted">No active sessions listed.</p>
            ) : (
              <ul className="mt-3 flex flex-col divide-y divide-ide-border">
                {sessions.map((s) => (
                  <li key={s.id} className="flex items-center gap-3 py-2.5 text-[12px]">
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-mono text-ide-text">
                        {s.id.slice(0, 12)}…{s.current ? " (this device)" : ""}
                      </p>
                      <p className="truncate text-ide-faint">
                        {s.user_agent || "unknown device"}
                        {s.ip_address ? ` · ${s.ip_address}` : ""}
                        {s.created_at
                          ? ` · since ${new Date(s.created_at).toLocaleString()}`
                          : ""}
                      </p>
                    </div>
                    <button
                      onClick={() => void revoke(s.id)}
                      className="flex shrink-0 items-center gap-1 rounded px-2 py-1 text-ide-error hover:bg-ide-hover"
                      aria-label={`Revoke session ${s.id}`}
                    >
                      <Trash2 size={13} /> Revoke
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <button
              className="btn-secondary mt-4"
              onClick={() => void logoutAll().then(() => router.push("/login"))}
            >
              Log out from all devices
            </button>
          </section>

          <section className="mt-4 card p-5">
            <h2 className="text-[14px] font-semibold text-ide-heading">Change password</h2>
            <form onSubmit={changePassword} className="mt-3 flex flex-col gap-3">
              <div>
                <label htmlFor="current-pw" className={labelCls}>Current password</label>
                <input id="current-pw" type="password" required autoComplete="current-password"
                  className={inputCls} value={currentPw}
                  onChange={(e) => setCurrentPw(e.target.value)} />
              </div>
              <div>
                <label htmlFor="new-pw" className={labelCls}>New password</label>
                <input id="new-pw" type="password" required minLength={10}
                  autoComplete="new-password" className={inputCls} value={newPw}
                  onChange={(e) => setNewPw(e.target.value)} />
              </div>
              {pwMsg && <p className="text-[12px] text-ide-muted">{pwMsg}</p>}
              <button type="submit" className={primaryBtnCls}>Change password</button>
            </form>
          </section>
        </div>
    </AppShell>
  );
}

export default function SettingsPage() {
  return (
    <RequireAuth>
      <Settings />
    </RequireAuth>
  );
}
