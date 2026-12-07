"use client";
import { CheckCircle2, Info, X, XCircle } from "lucide-react";
import { useStore } from "@/lib/store";
import { cx } from "@/lib/utils";

export default function Toasts() {
  const toasts = useStore((s) => s.toasts);
  const dismiss = useStore((s) => s.dismissToast);
  return (
    <div className="pointer-events-none fixed bottom-10 right-4 z-[90] flex w-80 flex-col gap-2" aria-live="polite">
      {toasts.map((t) => (
        <div
          key={t.id}
          role={t.kind === "error" ? "alert" : "status"}
          className={cx(
            "pointer-events-auto flex items-start gap-2 rounded border bg-ide-surface px-3 py-2.5 text-[13px] text-ide-text shadow-lg",
            t.kind === "success" && "border-ide-success/50",
            t.kind === "error" && "border-ide-error/60",
            t.kind === "info" && "border-ide-border",
          )}
        >
          {t.kind === "success" && <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-ide-success" />}
          {t.kind === "error" && <XCircle size={16} className="mt-0.5 shrink-0 text-ide-error" />}
          {t.kind === "info" && <Info size={16} className="mt-0.5 shrink-0 text-ide-link" />}
          <span className="flex-1 leading-snug">{t.message}</span>
          <button
            onClick={() => dismiss(t.id)}
            aria-label="Dismiss notification"
            className="shrink-0 rounded p-0.5 text-ide-muted hover:bg-ide-hover hover:text-ide-heading"
          >
            <X size={14} />
          </button>
        </div>
      ))}
    </div>
  );
}
