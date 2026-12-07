"use client";
import { useEffect } from "react";
import { cx } from "@/lib/utils";

export interface ConfirmRequest {
  title: string;
  message: string;
  confirmLabel: string;
  danger?: boolean;
  onConfirm: () => void;
}

export default function ConfirmDialog({
  request,
  onClose,
}: {
  request: ConfirmRequest | null;
  onClose: () => void;
}) {
  useEffect(() => {
    if (!request) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key === "Enter") {
        request.onConfirm();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [request, onClose]);

  if (!request) return null;
  return (
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-black/50 p-4 backdrop-blur-[1px]" role="dialog" aria-modal="true" aria-label={request.title}>
      <div className="w-full max-w-md rounded-lg border border-ide-border bg-ide-surface shadow-2xl">
        <div className="px-5 pt-5">
          <h2 className="text-[15px] font-semibold text-ide-heading">{request.title}</h2>
          <p className="mt-2 whitespace-pre-line text-[13px] leading-relaxed text-ide-text">{request.message}</p>
        </div>
        <div className="flex justify-end gap-2 px-5 py-4">
          <button
            onClick={onClose}
            className="rounded border border-ide-border bg-ide-elevated px-4 py-1.5 text-[13px] font-medium text-ide-heading hover:bg-ide-hover"
          >
            Cancel
          </button>
          <button
            autoFocus
            onClick={() => {
              request.onConfirm();
              onClose();
            }}
            className={cx(
              "rounded px-4 py-1.5 text-[13px] font-medium text-white",
              request.danger ? "bg-red-600 hover:bg-red-700" : "bg-ide-accent hover:bg-ide-accentHover",
            )}
          >
            {request.confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
