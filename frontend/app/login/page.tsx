"use client";
import Link from "next/link";
import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Loader2 } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { AuthShell, FormError, inputCls, labelCls, primaryBtnCls } from "@/components/AuthShell";
import { ApiError } from "@/lib/auth";

function LoginForm() {
  const { login } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email.trim(), password);
      router.replace(params.get("next") || "/");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Login failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell title="Sign in" subtitle="Access your assigned SDE assessments.">
      <form onSubmit={submit} className="flex flex-col gap-3">
        <FormError message={error} />
        <div>
          <label htmlFor="email" className={labelCls}>Email</label>
          <input id="email" type="email" required autoComplete="email"
            className={inputCls} value={email}
            onChange={(e) => setEmail(e.target.value)} />
        </div>
        <div>
          <label htmlFor="password" className={labelCls}>Password</label>
          <input id="password" type="password" required autoComplete="current-password"
            className={inputCls} value={password}
            onChange={(e) => setPassword(e.target.value)} />
        </div>
        <button type="submit" disabled={busy} className={primaryBtnCls}>
          {busy && <Loader2 size={14} className="animate-spin" />} Sign in
        </button>
        <div className="flex justify-between text-[12px]">
          <Link href="/forgot-password" className="text-ide-link hover:underline">
            Forgot password?
          </Link>
          <Link
            href={params.get("next") ? `/register?next=${encodeURIComponent(params.get("next")!)}` : "/register"}
            className="text-ide-link hover:underline"
          >
            Create account
          </Link>
        </div>
      </form>
    </AuthShell>
  );
}

export default function LoginPage() {
  return (
    <Suspense>
      <LoginForm />
    </Suspense>
  );
}
