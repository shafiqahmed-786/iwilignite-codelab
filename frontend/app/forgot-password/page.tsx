"use client";
import Link from "next/link";
import { useState } from "react";
import { Loader2 } from "lucide-react";
import { AuthShell, FormError, inputCls, labelCls, primaryBtnCls } from "@/components/AuthShell";
import { ApiError, authApi } from "@/lib/auth";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await authApi.forgotPassword(email.trim());
      setSent(res.reset_token ?? "");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Request failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell title="Forgot password" subtitle="We will email you a single-use reset link.">
      {sent !== null ? (
        <div className="flex flex-col gap-3 text-[13px] leading-relaxed text-ide-muted">
          <p>If an account exists for <span className="text-ide-text">{email}</span>,
            a reset link is on its way.</p>
          {sent && (
            <p className="rounded border border-ide-border bg-ide-editor px-3 py-2 font-mono text-2xs">
              dev reset token: {sent}
              <br />
              <Link className="text-ide-link hover:underline"
                href={`/reset-password?token=${encodeURIComponent(sent)}`}>
                Reset now
              </Link>
            </p>
          )}
          <Link href="/login" className="text-ide-link hover:underline">Back to sign in</Link>
        </div>
      ) : (
        <form onSubmit={submit} className="flex flex-col gap-3">
          <FormError message={error} />
          <div>
            <label htmlFor="email" className={labelCls}>Email</label>
            <input id="email" type="email" required autoComplete="email" className={inputCls}
              value={email} onChange={(e) => setEmail(e.target.value)} />
          </div>
          <button type="submit" disabled={busy} className={primaryBtnCls}>
            {busy && <Loader2 size={14} className="animate-spin" />} Send reset link
          </button>
        </form>
      )}
    </AuthShell>
  );
}
