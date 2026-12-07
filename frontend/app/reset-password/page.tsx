"use client";
import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { CheckCircle2, Loader2 } from "lucide-react";
import { AuthShell, FormError, inputCls, labelCls, primaryBtnCls } from "@/components/AuthShell";
import { ApiError, authApi } from "@/lib/auth";

function formatResetError(message: string): string {
  const lower = message.toLowerCase();
  if (lower.includes("invalid or expired")) {
    return "This reset token is invalid, already used, or has expired. Request a new password-reset link.";
  }
  if (lower.includes("already been used")) {
    return "This reset token has already been used. Reset links are single-use — request a new link.";
  }
  if (lower.includes("expired")) {
    return "This reset token has expired. Reset links expire after 2 hours — request a new link.";
  }
  if (lower.includes("invalid token")) {
    return "Invalid reset token. Check the link from your email or request a new reset link.";
  }
  return message;
}

function ResetForm() {
  const params = useSearchParams();
  const urlToken = params.get("token") || "";
  const [token, setToken] = useState(urlToken);
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);

  useEffect(() => {
    if (urlToken) setToken(urlToken);
  }, [urlToken]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmedToken = token.trim();
    if (!trimmedToken) {
      setError("Reset token is required.");
      return;
    }
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await authApi.resetPassword(trimmedToken, password);
      setDone(true);
    } catch (err) {
      const raw = err instanceof ApiError ? err.message : "Password reset failed";
      setError(formatResetError(raw));
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell
      title="Reset password"
      subtitle="Reset tokens are single-use and expire after 2 hours."
    >
      {done ? (
        <div className="flex flex-col gap-3 text-[13px] leading-relaxed text-ide-muted">
          <p role="status" className="flex items-center gap-2 text-ide-success">
            <CheckCircle2 size={16} /> Password updated successfully. All existing sessions were signed out.
          </p>
          <Link href="/login" className={primaryBtnCls}>
            Sign in with new password
          </Link>
        </div>
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-3">
          <FormError message={error} />
          {urlToken && !error && (
            <p className="rounded border border-ide-border bg-ide-editor px-3 py-2 text-[12px] text-ide-muted">
              Reset token loaded from your email link.
            </p>
          )}
          <div>
            <label htmlFor="token" className={labelCls}>Reset token</label>
            <input id="token" required className={inputCls} value={token}
              onChange={(e) => setToken(e.target.value)} />
          </div>
          <div>
            <label htmlFor="password" className={labelCls}>New password</label>
            <input id="password" type="password" required minLength={10}
              autoComplete="new-password" className={inputCls}
              value={password} onChange={(e) => setPassword(e.target.value)} />
            <p className="mt-1 text-[11px] text-ide-faint">At least 10 characters.</p>
          </div>
          <div>
            <label htmlFor="confirmPassword" className={labelCls}>Confirm new password</label>
            <input id="confirmPassword" type="password" required minLength={10}
              autoComplete="new-password" className={inputCls}
              value={confirmPassword} onChange={(e) => setConfirmPassword(e.target.value)} />
          </div>
          <button type="submit" disabled={busy} className={primaryBtnCls}>
            {busy && <Loader2 size={14} className="animate-spin" />} Set new password
          </button>
          <div className="flex justify-between text-[12px]">
            <Link href="/forgot-password" className="text-ide-link hover:underline">
              Request a new reset link
            </Link>
            <Link href="/login" className="text-ide-link hover:underline">
              Back to sign in
            </Link>
          </div>
        </form>
      )}
    </AuthShell>
  );
}

export default function ResetPasswordPage() {
  return (
    <Suspense>
      <ResetForm />
    </Suspense>
  );
}
