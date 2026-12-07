"use client";
import { useState } from "react";
import { CheckCircle2, Circle, CircleDot, FlaskConical } from "lucide-react";
import { useStore } from "@/lib/store";
import { cx } from "@/lib/utils";
import ConfirmDialog, { type ConfirmRequest } from "./ConfirmDialog";

export default function TaskList() {
  const tasks = useStore((s) => s.tasks);
  const currentTask = useStore((s) => s.currentTask);
  const dirty = useStore((s) => s.dirty);
  const selectTask = useStore((s) => s.selectTask);
  const saveAll = useStore((s) => s.saveAll);
  const toast = useStore((s) => s.toast);
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
  const [switching, setSwitching] = useState<string | null>(null);

  const doSwitch = async (taskId: string) => {
    setSwitching(taskId);
    try {
      await selectTask(taskId);
    } catch (e) {
      toast("error", e instanceof Error ? e.message : "Could not load task");
    } finally {
      setSwitching(null);
    }
  };

  const requestSwitch = (taskId: string) => {
    if (taskId === currentTask?.id) return;
    const dirtyCount = Object.keys(dirty).length;
    if (dirtyCount === 0) {
      void doSwitch(taskId);
      return;
    }
    setConfirm({
      title: "Unsaved changes",
      message: `You have ${dirtyCount} unsaved file(s) in the current workspace. Save them before switching tasks?`,
      confirmLabel: "Save & switch",
      onConfirm: () => {
        void (async () => {
          if (await saveAll()) await doSwitch(taskId);
        })();
      },
    });
  };

  return (
    <div className="flex h-full flex-col overflow-y-auto">
      <h2 className="px-4 pb-2 pt-3 text-2xs font-semibold uppercase tracking-wider text-ide-muted">
        Assessment tasks
      </h2>
      <div className="space-y-2 px-3 pb-4">
        {tasks.map((task, idx) => {
          const active = task.id === currentTask?.id;
          return (
            <button
              key={task.id}
              onClick={() => requestSwitch(task.id)}
              disabled={switching !== null}
              aria-current={active ? "true" : undefined}
              className={cx(
                "w-full rounded border p-3 text-left transition-colors disabled:opacity-60",
                active
                  ? "border-ide-link/60 bg-ide-selected/50"
                  : "border-ide-border bg-ide-surface hover:border-ide-link/40 hover:bg-ide-hover/60",
              )}
            >
              <div className="flex items-start gap-2">
                {task.completion_status === "completed" ? (
                  <CheckCircle2 size={17} className="mt-0.5 shrink-0 text-ide-success" />
                ) : task.completion_status === "in_progress" ? (
                  <CircleDot size={17} className="mt-0.5 shrink-0 text-ide-warning" />
                ) : (
                  <Circle size={17} className="mt-0.5 shrink-0 text-ide-faint" />
                )}
                <div className="min-w-0 flex-1">
                  <div className="text-2xs uppercase tracking-wide text-ide-faint">
                    Task {idx + 1} · {task.language}
                  </div>
                  <div className="mt-0.5 text-[13px] font-medium leading-snug text-ide-heading">
                    {task.title}
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-1.5">
                    <span className="rounded bg-ide-elevated px-1.5 py-0.5 text-2xs text-ide-muted">
                      {task.difficulty}
                    </span>
                    <span className="flex items-center gap-1 rounded bg-ide-elevated px-1.5 py-0.5 text-2xs text-ide-muted">
                      <FlaskConical size={11} /> {task.test_count} tests
                    </span>
                    <span
                      className={cx(
                        "rounded px-1.5 py-0.5 text-2xs font-medium",
                        task.completion_status === "completed"
                          ? "bg-ide-success/15 text-ide-success"
                          : task.completion_status === "in_progress"
                            ? "bg-ide-warning/15 text-ide-warning"
                            : "bg-ide-elevated text-ide-muted",
                      )}
                    >
                      {task.completion_status.replace("_", " ")}
                    </span>
                  </div>
                  {switching === task.id && (
                    <div className="mt-1.5 text-2xs text-ide-muted">Loading workspace…</div>
                  )}
                </div>
              </div>
            </button>
          );
        })}
        {tasks.length === 0 && (
          <p className="px-1 py-4 text-[13px] text-ide-muted">No tasks available.</p>
        )}
      </div>
      <ConfirmDialog request={confirm} onClose={() => setConfirm(null)} />
    </div>
  );
}
