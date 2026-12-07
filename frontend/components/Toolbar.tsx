"use client";
import { Code2, FlaskConical, Loader2, PanelRight, Play, Save, Send } from "lucide-react";
import { useStore } from "@/lib/store";
import { cx } from "@/lib/utils";
import ThemeToggle from "./ThemeToggle";

export default function Toolbar({ onSubmitRequest }: { onSubmitRequest: () => void }) {
  const task = useStore((s) => s.currentTask);
  const saveStatus = useStore((s) => s.saveStatus);
  const dirty = useStore((s) => s.dirty);
  const busy = useStore((s) => s.busy);
  const backendStatus = useStore((s) => s.backendStatus);
  const instructionsOpen = useStore((s) => s.instructionsOpen);
  const saveAll = useStore((s) => s.saveAll);
  const runCode = useStore((s) => s.runCode);
  const runTests = useStore((s) => s.runTests);
  const setInstructionsOpen = useStore((s) => s.setInstructionsOpen);
  const toast = useStore((s) => s.toast);

  const dirtyCount = Object.keys(dirty).length;
  const statusLabel =
    saveStatus === "saving"
      ? "Saving…"
      : dirtyCount > 0
        ? `Unsaved (${dirtyCount})`
        : saveStatus === "error"
          ? "Save failed"
          : "Saved";

  const btn =
    "flex items-center gap-1.5 rounded px-2.5 py-1.5 text-[13px] font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50";

  return (
    <header className="flex h-12 shrink-0 items-center gap-2.5 border-b border-ide-border bg-ide-activity px-3">
      <div className="flex items-center gap-2">
        <span className="flex h-7 w-7 items-center justify-center rounded bg-ide-accent text-white">
          <Code2 size={17} />
        </span>
        <span className="hidden whitespace-nowrap text-[14px] font-semibold text-ide-heading sm:block">
          iWilignite <span className="font-normal text-ide-muted">CodeLab</span>
        </span>
      </div>

      <div className="h-6 w-px bg-ide-border" aria-hidden />

      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2">
          <span className="truncate text-[13px] font-medium text-ide-heading" title={task?.title}>
            {task?.title ?? "No task selected"}
          </span>
          {task && (
            <span className="hidden shrink-0 rounded border border-ide-border bg-ide-elevated px-1.5 py-0.5 text-2xs text-ide-muted md:block">
              {task.language}
            </span>
          )}
          {task && (
            <span
              className={cx(
                "hidden shrink-0 rounded px-1.5 py-0.5 text-2xs font-medium lg:block",
                task.completion_status === "completed"
                  ? "bg-ide-success/15 text-ide-success"
                  : task.completion_status === "in_progress"
                    ? "bg-ide-warning/15 text-ide-warning"
                    : "bg-ide-elevated text-ide-muted",
              )}
            >
              {task.completion_status.replace("_", " ")}
            </span>
          )}
        </div>
      </div>

      <div className="hidden items-center gap-1.5 text-2xs text-ide-muted md:flex" title={`Backend: ${backendStatus}`}>
        <span
          className={cx(
            "h-2 w-2 rounded-full",
            backendStatus === "online" && "bg-ide-success",
            backendStatus === "offline" && "bg-ide-error",
            backendStatus === "checking" && "animate-pulse bg-ide-warning",
          )}
        />
        <span>{statusLabel}</span>
      </div>

      <button
        className={cx(btn, "border border-ide-border bg-ide-surface text-ide-text hover:bg-ide-hover")}
        disabled={dirtyCount === 0 || saveStatus === "saving" || !!busy}
        onClick={async () => {
          if (await saveAll()) toast("success", "All changes saved");
        }}
        title="Save all changed files (Ctrl+S saves the active file)"
      >
        {saveStatus === "saving" ? <Loader2 size={15} className="animate-spin" /> : <Save size={15} />}
        <span className="hidden lg:inline">Save</span>
        {dirtyCount > 0 && (
          <span className="rounded-full bg-ide-accent px-1.5 text-2xs text-white">{dirtyCount}</span>
        )}
      </button>

      <button
        className={cx(btn, "border border-ide-border bg-ide-surface text-ide-text hover:bg-ide-hover")}
        disabled={!!busy || !task}
        onClick={() => void runCode()}
        title="Run code (Ctrl+Enter)"
      >
        {busy === "run" ? <Loader2 size={15} className="animate-spin" /> : <Play size={15} className="text-ide-success" />}
        <span className="hidden lg:inline">{busy === "run" ? "Running…" : "Run Code"}</span>
      </button>

      <button
        className={cx(btn, "border border-ide-border bg-ide-surface text-ide-text hover:bg-ide-hover")}
        disabled={!!busy || !task}
        onClick={() => void runTests()}
        title="Run predefined tests (Ctrl+Shift+Enter)"
      >
        {busy === "test" ? <Loader2 size={15} className="animate-spin" /> : <FlaskConical size={15} className="text-ide-link" />}
        <span className="hidden lg:inline">{busy === "test" ? "Testing…" : "Run Tests"}</span>
      </button>

      <button
        className={cx(btn, "bg-ide-accent text-white hover:bg-ide-accentHover")}
        disabled={!!busy || !task}
        onClick={onSubmitRequest}
        title="Save, run the full test suite and record a submission"
      >
        {busy === "submit" ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />}
        <span className="hidden sm:inline">{busy === "submit" ? "Submitting…" : "Submit Task"}</span>
      </button>

      <ThemeToggle compact />

      <button
        className={cx(
          "rounded p-1.5 text-ide-muted hover:bg-ide-hover hover:text-ide-heading",
          instructionsOpen && "bg-ide-selected/70 text-ide-heading",
        )}
        onClick={() => setInstructionsOpen(!instructionsOpen)}
        title="Toggle task instructions"
        aria-label="Toggle task instructions"
        aria-pressed={instructionsOpen}
      >
        <PanelRight size={17} />
      </button>
    </header>
  );
}
