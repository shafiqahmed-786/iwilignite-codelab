"use client";
import Link from "next/link";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { CheckCircle2, Loader2 } from "lucide-react";
import { AuthShell, FormError, inputCls, labelCls, primaryBtnCls } from "@/components/AuthShell";
import { ApiError, authApi } from "@/lib/auth";

function RegisterForm() {
  const params = useSearchParams();
  const nextParam = params.get("next");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);

  const loginHref = nextParam ? `/login?next=${encodeURIComponent(nextParam)}` : "/login";

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await authApi.register(name.trim(), email.trim(), password);
      setDone(res.verification_token ?? "");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Registration failed");
    } finally {
      setBusy(false);
    }
  };

  if (done !== null) {
    return (
      <AuthShell title="Verify your email">
        <div className="flex flex-col gap-3 text-[13px] leading-relaxed text-ide-muted">
          <p className="flex items-center gap-2 text-ide-success">
            <CheckCircle2 size={16} /> Account created.
          </p>
          <p>We sent a verification link to <span className="text-ide-text">{email}</span>.
            Verify your email before signing in.</p>
          {done && (
            <p className="rounded border border-ide-border bg-ide-editor px-3 py-2 font-mono text-2xs">
              dev verification token: {done}
              <br />
              <Link className="text-ide-link hover:underline"
                href={`/verify-email?token=${encodeURIComponent(done)}`}>
                Verify now
              </Link>
            </p>
          )}
          <Link href={loginHref} className="text-ide-link hover:underline">Go to sign in</Link>
        </div>
      </AuthShell>
    );
  }

  return (
    <AuthShell title="Create account" subtitle="Register, then join your organization by invitation.">
      <form onSubmit={submit} className="flex flex-col gap-3">
        <FormError message={error} />
        <div>
          <label htmlFor="name" className={labelCls}>Name</label>
          <input id="name" required autoComplete="name" className={inputCls}
            value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div>
          <label htmlFor="email" className={labelCls}>Email</label>
          <input id="email" type="email" required autoComplete="email" className={inputCls}
            value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>
        <div>
          <label htmlFor="password" className={labelCls}>Password</label>
          <input id="password" type="password" required minLength={10}
            autoComplete="new-password" className={inputCls}
            value={password} onChange={(e) => setPassword(e.target.value)} />
          <p className="mt-1 text-2xs text-ide-faint">At least 10 characters.</p>
        </div>
        <button type="submit" disabled={busy} className={primaryBtnCls}>
          {busy && <Loader2 size={14} className="animate-spin" />} Create account
        </button>
        <p className="text-[12px] text-ide-muted">
          Already registered?{" "}
          <Link href={loginHref} className="text-ide-link hover:underline">Sign in</Link>
        </p>
      </form>
    </AuthShell>
  );
}

export default function RegisterPage() {
  return (
    <Suspense>
      <RegisterForm />
    </Suspense>
  );
}
