"use client";
import Link from "next/link";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { CheckCircle2, Loader2, LogOut } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import {
  AuthShell,
  FormError,
  ghostBtnCls,
  inputCls,
  labelCls,
  primaryBtnCls,
} from "@/components/AuthShell";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/auth";

function AcceptInvitationForm() {
  const params = useSearchParams();
  const router = useRouter();
  const { user, loading, refreshMe, logout } = useAuth();
  const urlToken = params.get("token") || "";
  const [token, setToken] = useState(urlToken);
  const [state, setState] = useState<"idle" | "busy" | "done" | "error">("idle");
  const [error, setError] = useState<string | null>(null);
  const [accepted, setAccepted] = useState<{ tenantName: string; role: string } | null>(null);
  const autoRan = useRef(false);

  useEffect(() => {
    if (urlToken) setToken(urlToken);
  }, [urlToken]);

  const accept = useCallback(
    async (value: string) => {
      const trimmed = value.trim();
      if (!trimmed) {
        setState("error");
        setError("Invitation token is required.");
        return;
      }
      setState("busy");
      setError(null);
      try {
        const res = await api.acceptInvitation(trimmed);
        await refreshMe();
        setAccepted({ tenantName: res.tenant.name, role: res.role });
        setState("done");
      } catch (err) {
        setState("error");
        setError(err instanceof ApiError ? err.message : "Could not accept invitation");
      }
    },
    [refreshMe],
  );

  useEffect(() => {
    if (!loading && user && urlToken && !autoRan.current) {
      autoRan.current = true;
      void accept(urlToken);
    }
  }, [loading, user, urlToken, accept]);

  const nextTarget = urlToken
    ? `/accept-invitation?token=${encodeURIComponent(urlToken)}`
    : "/accept-invitation";

  if (loading) {
    return (
      <AuthShell title="Accept invitation">
        <p className="flex items-center gap-2 text-[13px] text-ide-muted">
          <Loader2 size={14} className="animate-spin text-ide-link" /> Checking your session…
        </p>
      </AuthShell>
    );
  }

  if (!user) {
    return (
      <AuthShell
        title="Organization invitation"
        subtitle="Sign in or create an account with the invited email address to accept."
      >
        <div className="flex flex-col gap-3 text-[13px] leading-relaxed text-ide-muted">
          {urlToken && (
            <p className="rounded border border-ide-border bg-ide-editor px-3 py-2 text-[12px]">
              Invitation link detected. After signing in or verifying a new account,
              you will return here to complete joining the organization.
            </p>
          )}
          <Link href={`/login?next=${encodeURIComponent(nextTarget)}`} className={primaryBtnCls}>
            Sign in to accept
          </Link>
          <Link
            href={`/register?next=${encodeURIComponent(nextTarget)}`}
            className="text-center text-[12px] text-ide-link hover:underline"
          >
            New to iWilignite CodeLab? Create an account
          </Link>
        </div>
      </AuthShell>
    );
  }

  if (state === "done" && accepted) {
    return (
      <AuthShell title="Invitation accepted">
        <div className="flex flex-col gap-3 text-[13px] leading-relaxed text-ide-muted">
          <p role="status" className="flex items-center gap-2 text-ide-success">
            <CheckCircle2 size={16} /> Joined {accepted.tenantName} as {accepted.role}.
          </p>
          <Link href="/" className={primaryBtnCls}>
            Go to assessments
          </Link>
        </div>
      </AuthShell>
    );
  }

  return (
    <AuthShell
      title="Accept invitation"
      subtitle={`Signed in as ${user.email}. Invitations are single-use and expire after 7 days.`}
    >
      <form
        className="flex flex-col gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          void accept(token);
        }}
      >
        <FormError message={error} />
        <div>
          <label htmlFor="token" className={labelCls}>Invitation token</label>
          <input
            id="token"
            required
            className={inputCls}
            value={token}
            onChange={(e) => setToken(e.target.value)}
          />
        </div>
        <button type="submit" disabled={state === "busy"} className={primaryBtnCls}>
          {state === "busy" && <Loader2 size={14} className="animate-spin" />}
          Accept invitation
        </button>
        <div className="flex items-center justify-between text-[12px]">
          <button
            type="button"
            className={ghostBtnCls}
            onClick={() =>
              void logout().then(() =>
                router.push(`/login?next=${encodeURIComponent(nextTarget)}`),
              )
            }
          >
            <LogOut size={13} /> Switch account
          </button>
          <Link href="/" className="text-ide-link hover:underline">
            Back to dashboard
          </Link>
        </div>
      </form>
    </AuthShell>
  );
}

export default function AcceptInvitationPage() {
  return (
    <Suspense>
      <AcceptInvitationForm />
    </Suspense>
  );
}
