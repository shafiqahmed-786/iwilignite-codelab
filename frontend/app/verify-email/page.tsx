"use client";
import Link from "next/link";
import { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { CheckCircle2, Loader2, XCircle } from "lucide-react";
import { AuthShell, FormError, inputCls, labelCls, primaryBtnCls } from "@/components/AuthShell";
import { ApiError, authApi } from "@/lib/auth";

function VerifyForm() {
  const params = useSearchParams();
  const [token, setToken] = useState(params.get("token") || "");
  const [state, setState] = useState<"idle" | "busy" | "done" | "error">("idle");
  const [error, setError] = useState<string | null>(null);
  const autoRan = useRef(false);

  const verify = async (value: string) => {
    setState("busy");
    setError(null);
    try {
      await authApi.verifyEmail(value.trim());
      setState("done");
    } catch (err) {
      setState("error");
      setError(err instanceof ApiError ? err.message : "Verification failed");
    }
  };

  useEffect(() => {
    const fromUrl = params.get("token");
    if (fromUrl && !autoRan.current) {
      autoRan.current = true;
      void verify(fromUrl);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <AuthShell title="Verify email">
      {state === "done" ? (
        <div className="flex flex-col gap-3 text-[13px] text-ide-muted">
          <p className="flex items-center gap-2 text-ide-success">
            <CheckCircle2 size={16} /> Email verified.
          </p>
          <Link href="/login" className="text-ide-link hover:underline">Sign in</Link>
        </div>
      ) : (
        <form
          className="flex flex-col gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            void verify(token);
          }}
        >
          <FormError message={error} />
          {state === "error" && (
            <p className="flex items-center gap-2 text-[12px] text-ide-error">
              <XCircle size={14} /> The link may have expired — paste a fresh token below.
            </p>
          )}
          <div>
            <label htmlFor="token" className={labelCls}>Verification token</label>
            <input id="token" required className={inputCls} value={token}
              onChange={(e) => setToken(e.target.value)} />
          </div>
          <button type="submit" disabled={state === "busy"} className={primaryBtnCls}>
            {state === "busy" && <Loader2 size={14} className="animate-spin" />}
            Verify email
          </button>
        </form>
      )}
    </AuthShell>
  );
}

export default function VerifyEmailPage() {
  return (
    <Suspense>
      <VerifyForm />
    </Suspense>
  );
}
