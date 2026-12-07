"use client";
import { CheckCircle2, CircleAlert, FolderGit2, XCircle } from "lucide-react";
import { useStore } from "@/lib/store";
import { cx, languageForPath } from "@/lib/utils";

export default function StatusBar() {
  const task = useStore((s) => s.currentTask);
  const workspaceId = useStore((s) => s.workspaceId);
  const activePath = useStore((s) => s.activePath);
  const cursor = useStore((s) => s.cursor);
  const backendStatus = useStore((s) => s.backendStatus);
  const workerStatus = useStore((s) => s.workerStatus);
  const lastJob = useStore((s) => s.lastJob);
  const dirty = useStore((s) => s.dirty);
  const bottomOpen = useStore((s) => s.bottomOpen);
  const setBottom = useStore((s) => s.setBottom);

  const tests = lastJob?.test_results;
  const problems = tests ? tests.failed : lastJob && lastJob.status !== "completed" ? 1 : 0;

  return (
    <footer className="flex h-6 shrink-0 items-center gap-4 bg-ide-statusbar px-3 text-2xs text-white">
      <span className="flex items-center gap-1" title="Workspace">
        <FolderGit2 size={13} />
        {workspaceId ?? "no workspace"}
      </span>
      {task && (
        <span className="hidden items-center gap-1 sm:flex">
          {task.completion_status === "completed" ? <CheckCircle2 size={13} /> : <CircleAlert size={13} />}
          {task.title}
        </span>
      )}
      <button
        onClick={() => setBottom(true, problems > 0 ? "problems" : "output")}
        className="flex items-center gap-1 rounded px-1 hover:bg-white/15"
        title="Show problems"
      >
        <XCircle size={13} /> {problems}
        {tests && <span className="ml-1">· tests {tests.passed}/{tests.total}</span>}
      </button>
      <span className={cx(Object.keys(dirty).length > 0 ? "text-yellow-200" : "text-white/85")}>
        {Object.keys(dirty).length > 0 ? `${Object.keys(dirty).length} unsaved` : "saved"}
      </span>
      <div className="flex-1" />
      <span className="hidden md:inline" title={`Execution worker: ${workerStatus ?? "unknown"}`}>
        backend {backendStatus}
        {workerStatus ? ` · worker ${workerStatus}` : ""}
      </span>
      <button onClick={() => setBottom(!bottomOpen)} className="rounded px-1 hover:bg-white/15" title="Toggle panel (Ctrl+`)">
        panel
      </button>
      {activePath && (
        <>
          <span>Ln {cursor.line}, Col {cursor.column}</span>
          <span className="hidden sm:inline">UTF-8</span>
          <span className="capitalize">{languageForPath(activePath)}</span>
        </>
      )}
    </footer>
  );
}
