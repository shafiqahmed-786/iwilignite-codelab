"use client";
import { CheckCircle2, ChevronRight, Circle, FlaskConical, X } from "lucide-react";
import { useStore } from "@/lib/store";
import { cx } from "@/lib/utils";
import MarkdownView from "./MarkdownView";

export default function TaskPanel() {
  const task = useStore((s) => s.currentTask);
  const taskTests = useStore((s) => s.taskTests);
  const lastJob = useStore((s) => s.lastJob);
  const submission = useStore((s) => s.submission);
  const setInstructionsOpen = useStore((s) => s.setInstructionsOpen);
  const openFile = useStore((s) => s.openFile);
  const files = useStore((s) => s.files);

  if (!task)
    return (
      <div className="flex h-full items-center justify-center p-6 text-center text-[13px] text-ide-muted">
        Select a task to see its instructions.
      </div>
    );

  const testResults = submission?.test_results ?? lastJob?.test_results ?? null;
  const resultByName = new Map((testResults?.tests ?? []).map((t) => [t.name, t]));

  return (
    <div className="flex h-full flex-col bg-ide-sidebar">
      <div className="flex items-center justify-between border-b border-ide-border px-4 py-2.5">
        <h2 className="text-2xs font-semibold uppercase tracking-wider text-ide-muted">
          Task instructions
        </h2>
        <button
          onClick={() => setInstructionsOpen(false)}
          aria-label="Close instructions panel"
          className="rounded p-1 text-ide-muted hover:bg-ide-hover hover:text-ide-heading"
        >
          <X size={15} />
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
        <h3 className="text-[16px] font-semibold leading-snug text-ide-heading">{task.title}</h3>
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <span className="rounded bg-ide-elevated px-2 py-0.5 text-2xs text-ide-text">{task.difficulty}</span>
          <span className="rounded bg-ide-elevated px-2 py-0.5 text-2xs text-ide-text">{task.language}</span>
          <span className="flex items-center gap-1 rounded bg-ide-elevated px-2 py-0.5 text-2xs text-ide-text">
            <FlaskConical size={11} /> {task.test_count} predefined tests
          </span>
          <span
            className={cx(
              "rounded px-2 py-0.5 text-2xs font-medium",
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

        {submission && (
          <div
            className={cx(
              "mt-3 rounded border px-3 py-2 text-[13px]",
              submission.status === "completed"
                ? "border-ide-success/40 bg-ide-success/10 text-ide-success"
                : "border-ide-warning/40 bg-ide-warning/10 text-ide-warning",
            )}
            role="status"
          >
            Last submission: {submission.passed}/{submission.total} tests passed —{" "}
            {submission.status === "completed"
              ? "task completed."
              : "not complete yet. Fix the failing tests and submit again."}
          </div>
        )}

        <p className="mt-3 text-[13px] leading-relaxed text-ide-text">{task.description}</p>

        {task.requirements.length > 0 && (
          <>
            <h4 className="mb-1.5 mt-5 text-2xs font-semibold uppercase tracking-wider text-ide-muted">
              Requirements
            </h4>
            <ul className="space-y-1.5">
              {task.requirements.map((r) => (
                <li key={r} className="flex gap-2 text-[13px] leading-relaxed text-ide-text">
                  <ChevronRight size={14} className="mt-0.5 shrink-0 text-ide-link" />
                  <span>{r}</span>
                </li>
              ))}
            </ul>
          </>
        )}

        {task.acceptance_criteria.length > 0 && (
          <>
            <h4 className="mb-1.5 mt-5 text-2xs font-semibold uppercase tracking-wider text-ide-muted">
              Acceptance criteria
            </h4>
            <ul className="space-y-1.5">
              {task.acceptance_criteria.map((c) => (
                <li key={c} className="flex gap-2 text-[13px] leading-relaxed text-ide-text">
                  {task.completion_status === "completed" ? (
                    <CheckCircle2 size={15} className="mt-0.5 shrink-0 text-ide-success" />
                  ) : (
                    <Circle size={15} className="mt-0.5 shrink-0 text-ide-faint" />
                  )}
                  <span>{c}</span>
                </li>
              ))}
            </ul>
          </>
        )}

        {task.starter_files.length > 0 && (
          <>
            <h4 className="mb-1.5 mt-5 text-2xs font-semibold uppercase tracking-wider text-ide-muted">
              Starter files
            </h4>
            <ul className="space-y-1">
              {task.starter_files.map((p) => {
                const exists = files.some((f) => f.path === p && !f.is_directory);
                return (
                  <li key={p}>
                    <button
                      disabled={!exists}
                      onClick={() => openFile(p)}
                      className="font-mono text-[12px] text-ide-link hover:underline disabled:text-ide-faint disabled:no-underline"
                      title={exists ? `Open ${p}` : `${p} (not in workspace)`}
                    >
                      {p}
                    </button>
                  </li>
                );
              })}
            </ul>
          </>
        )}

        {task.instructions && (
          <>
            <h4 className="mb-1 mt-5 text-2xs font-semibold uppercase tracking-wider text-ide-muted">
              Instructions
            </h4>
            <MarkdownView markdown={task.instructions} />
          </>
        )}

        <h4 className="mb-1.5 mt-5 text-2xs font-semibold uppercase tracking-wider text-ide-muted">
          Predefined tests ({taskTests.length || task.test_count})
        </h4>
        <p className="mb-2 text-[12px] leading-relaxed text-ide-muted">
          Run Tests executes this suite against your saved code in the isolated
          execution worker. The task is complete only when every required test
          passes on submission.
        </p>
        {taskTests.length > 0 ? (
          <ul className="space-y-1 pb-4">
            {taskTests.map((t) => {
              const result = resultByName.get(t.name);
              return (
                <li key={t.name} className="rounded border border-ide-border bg-ide-code px-2.5 py-1.5">
                  <div className="flex items-center gap-2">
                    {result?.status === "passed" ? (
                      <CheckCircle2 size={14} className="shrink-0 text-ide-success" />
                    ) : result?.status === "failed" ? (
                      <Circle size={14} className="shrink-0 text-ide-error" />
                    ) : (
                      <Circle size={14} className="shrink-0 text-ide-faint" />
                    )}
                    <span className="min-w-0 flex-1 truncate font-mono text-[12px] text-ide-text" title={t.name}>
                      {t.name}
                    </span>
                    {result && (
                      <span className={cx("text-2xs font-medium", result.status === "passed" ? "text-ide-success" : "text-ide-error")}>
                        {result.status}
                      </span>
                    )}
                  </div>
                  {t.description && (
                    <p className="mt-0.5 pl-6 text-[12px] leading-snug text-ide-muted">{t.description}</p>
                  )}
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="pb-4 text-[13px] text-ide-muted">Test list unavailable.</p>
        )}
      </div>
    </div>
  );
}
