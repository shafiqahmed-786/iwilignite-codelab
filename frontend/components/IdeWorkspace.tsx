"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import dynamic from "next/dynamic";
import { Panel, PanelGroup, PanelResizeHandle } from "react-resizable-panels";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronRight,
  Loader2,
  RefreshCw,
  X,
  XCircle,
} from "lucide-react";
import { useStore } from "@/lib/store";
import { API_URL } from "@/lib/api";
import type { Submission } from "@/lib/types";
import Toolbar from "@/components/Toolbar";
import ActivityBar from "@/components/ActivityBar";
import FileExplorer, { FileIcon } from "@/components/FileExplorer";
import TaskList from "@/components/TaskList";
import SettingsPanel from "@/components/SettingsPanel";
import EditorTabs from "@/components/EditorTabs";
import BottomPanel from "@/components/BottomPanel";
import TaskPanel from "@/components/TaskPanel";
import StatusBar from "@/components/StatusBar";
import Toasts from "@/components/Toasts";
import ConfirmDialog, { type ConfirmRequest } from "@/components/ConfirmDialog";

// Monaco touches `window` at import time — load it client-side only.
const CodeEditor = dynamic(() => import("@/components/CodeEditor"), {
  ssr: false,
  loading: () => (
    <div className="flex flex-1 items-center justify-center bg-ide-editor text-[13px] text-ide-muted">
      Loading editor…
    </div>
  ),
});

export default function IdeWorkspace({
  workspaceId,
  taskId,
}: {
  workspaceId?: string;
  taskId?: string;
}) {
  const loading = useStore((s) => s.loading);
  const loadError = useStore((s) => s.loadError);
  const init = useStore((s) => s.init);
  const checkHealth = useStore((s) => s.checkHealth);
  const sidePanel = useStore((s) => s.sidePanel);
  const sidePanelOpen = useStore((s) => s.sidePanelOpen);
  const instructionsOpen = useStore((s) => s.instructionsOpen);
  const setInstructionsOpen = useStore((s) => s.setInstructionsOpen);
  const bottomOpen = useStore((s) => s.bottomOpen);
  const activePath = useStore((s) => s.activePath);
  const currentTask = useStore((s) => s.currentTask);
  const dirty = useStore((s) => s.dirty);

  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
  const [submissionResult, setSubmissionResult] = useState<Submission | null>(null);
  const startedRef = useRef(false);

  useEffect(() => {
    if (startedRef.current) return;
    startedRef.current = true;
    if (window.innerWidth < 1024) setInstructionsOpen(false);
    void init(workspaceId, taskId);
  }, [init, setInstructionsOpen, workspaceId, taskId]);

  useEffect(() => {
    const timer = setInterval(() => void checkHealth(), 30_000);
    return () => clearInterval(timer);
  }, [checkHealth]);

  const requestSubmit = useCallback(() => {
    const state = useStore.getState();
    const dirtyCount = Object.keys(state.dirty).length;
    setConfirm({
      title: "Submit task?",
      message:
        `Your workspace will be saved${dirtyCount ? ` (${dirtyCount} unsaved file(s))` : ""} and the ` +
        `predefined test suite (${state.currentTask?.test_count ?? 0} tests) will run in the isolated ` +
        `execution worker.\n\nThe task is marked completed only if every required test passes. ` +
        `You can keep editing and submit again afterwards.`,
      confirmLabel: "Submit",
      onConfirm: () => {
        void (async () => {
          const result = await useStore.getState().submitTask();
          if (result) setSubmissionResult(result);
        })();
      },
    });
  }, []);

  // Global shortcuts. Ctrl+F / Ctrl+H are intentionally NOT handled here so
  // Monaco's built-in find/replace works when the editor is focused. When
  // focus is inside Monaco, its own commands handle save/run/test, so we
  // skip those here to avoid double execution.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const mod = e.ctrlKey || e.metaKey;
      if (!mod) return;
      const state = useStore.getState();
      if (e.key === "`") {
        e.preventDefault();
        state.setBottom(!state.bottomOpen);
        return;
      }
      const inEditor = (e.target as HTMLElement | null)?.closest?.(".monaco-editor");
      if (inEditor) return;
      if (e.key.toLowerCase() === "s") {
        e.preventDefault();
        void state.saveActive().then((ok) => {
          if (ok && state.activePath) state.toast("success", `Saved ${state.activePath}`);
        });
      } else if (e.key === "Enter" && e.shiftKey) {
        e.preventDefault();
        void state.runTests();
      } else if (e.key === "Enter") {
        e.preventDefault();
        void state.runCode();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (loading) {
    return (
      <div className="flex h-screen flex-col items-center justify-center gap-3 bg-ide-bg">
        <Loader2 size={32} className="animate-spin text-ide-link" />
        <p className="text-[14px] text-ide-muted">Loading iWilignite CodeLab workspace…</p>
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="flex h-screen flex-col items-center justify-center gap-4 bg-ide-bg px-6 text-center">
        <AlertTriangle size={40} className="text-ide-warning" />
        <div>
          <h1 className="text-[18px] font-semibold text-ide-heading">Cannot reach the backend</h1>
          <p className="mt-2 max-w-md text-[14px] leading-relaxed text-ide-muted">{loadError}</p>
          <p className="mt-2 max-w-md text-[13px] leading-relaxed text-ide-faint">
            Start the backend and execution worker (for example with{" "}
            <code className="font-mono text-ide-text">docker compose up</code> from the project
            root, or run the FastAPI app on port 8000), then retry. API base URL:{" "}
            <code className="font-mono text-ide-text">{API_URL}</code>
          </p>
        </div>
        <button
          onClick={() => void init(workspaceId, taskId)}
          className="flex items-center gap-2 rounded bg-ide-accent px-4 py-2 text-[14px] font-medium text-white hover:bg-ide-accentHover"
        >
          <RefreshCw size={15} /> Retry connection
        </button>
        <Toasts />
      </div>
    );
  }

  const breadcrumb = activePath ? activePath.split("/") : [];

  return (
    <div className="flex h-screen flex-col bg-ide-bg">
      <Toolbar onSubmitRequest={requestSubmit} />

      <div className="flex min-h-0 flex-1">
        <ActivityBar />

        <PanelGroup direction="horizontal" autoSaveId="codelab-layout" className="min-w-0 flex-1">
          {sidePanelOpen && (
            <>
              <Panel
                id="side"
                order={1}
                defaultSize={18}
                minSize={12}
                maxSize={35}
                className="bg-ide-sidebar"
              >
                {sidePanel === "explorer" && <FileExplorer />}
                {sidePanel === "tasks" && <TaskList />}
                {sidePanel === "settings" && <SettingsPanel />}
              </Panel>
              <PanelResizeHandle className="resize-handle-x" />
            </>
          )}

          <Panel id="center" order={2} defaultSize={56} minSize={30}>
            <PanelGroup direction="vertical" autoSaveId="codelab-center">
              <Panel id="editor" order={1} defaultSize={72} minSize={25}>
                <div className="flex h-full flex-col bg-ide-editor">
                  <EditorTabs />
                  {activePath && (
                    <nav
                      aria-label="Breadcrumb"
                      className="flex h-6 shrink-0 items-center gap-0.5 overflow-x-auto border-b border-ide-border px-3 text-[12px] text-ide-muted"
                    >
                      <span className="shrink-0">{currentTask?.slug ?? "workspace"}</span>
                      {breadcrumb.map((part, idx) => (
                        <span key={idx} className="flex shrink-0 items-center gap-0.5">
                          <ChevronRight size={12} className="text-ide-faint" />
                          {idx === breadcrumb.length - 1 ? (
                            <span className="flex items-center gap-1 text-ide-text">
                              <FileIcon path={activePath} />
                              {part}
                              {activePath in dirty && (
                                <span className="h-1.5 w-1.5 rounded-full bg-ide-dot" title="Unsaved changes" />
                              )}
                            </span>
                          ) : (
                            <span>{part}</span>
                          )}
                        </span>
                      ))}
                    </nav>
                  )}
                  <CodeEditor />
                </div>
              </Panel>

              {bottomOpen && (
                <>
                  <PanelResizeHandle className="resize-handle-y" />
                  <Panel id="bottom" order={2} defaultSize={28} minSize={12} maxSize={70}>
                    <BottomPanel />
                  </Panel>
                </>
              )}
            </PanelGroup>
          </Panel>

          {instructionsOpen && (
            <>
              <PanelResizeHandle className="resize-handle-x" />
              <Panel
                id="instructions"
                order={3}
                defaultSize={26}
                minSize={16}
                maxSize={45}
                className="bg-ide-sidebar"
              >
                <TaskPanel />
              </Panel>
            </>
          )}
        </PanelGroup>
      </div>

      <StatusBar />
      <Toasts />
      <ConfirmDialog request={confirm} onClose={() => setConfirm(null)} />

      {submissionResult && (
        <div
          className="fixed inset-0 z-[80] flex items-center justify-center bg-black/50 p-4 backdrop-blur-[1px]"
          role="dialog"
          aria-modal="true"
          aria-label="Submission result"
        >
          <div className="w-full max-w-md rounded-lg border border-ide-border bg-ide-surface shadow-2xl">
            <div className="flex items-start justify-between px-5 pt-5">
              <div className="flex items-center gap-2.5">
                {submissionResult.status === "completed" ? (
                  <CheckCircle2 size={26} className="text-ide-success" />
                ) : (
                  <XCircle size={26} className="text-ide-warning" />
                )}
                <h2 className="text-[16px] font-semibold text-ide-heading">
                  {submissionResult.status === "completed"
                    ? "Task completed"
                    : "Submission recorded — not complete yet"}
                </h2>
              </div>
              <button
                onClick={() => setSubmissionResult(null)}
                aria-label="Close submission result"
                className="rounded p-1 text-ide-muted hover:bg-ide-hover hover:text-ide-heading"
              >
                <X size={16} />
              </button>
            </div>
            <div className="px-5 py-3 text-[13px] leading-relaxed text-ide-text">
              <p>
                <strong className="text-ide-heading">
                  {submissionResult.passed}/{submissionResult.total}
                </strong>{" "}
                predefined tests passed.
              </p>
              <p className="mt-1.5 text-ide-muted">
                {submissionResult.status === "completed"
                  ? "Every required test passed. Your submitted source files have been recorded."
                  : "Completion requires all required tests to pass. Check the Problems panel for failing tests, fix them, and submit again."}
              </p>
              <p className="mt-2 font-mono text-2xs text-ide-faint">
                submission {submissionResult.id} ·{" "}
                {new Date(submissionResult.created_at).toLocaleString()}
              </p>
            </div>
            <div className="flex justify-end gap-2 px-5 pb-5">
              <button
                onClick={() => {
                  setSubmissionResult(null);
                  useStore.getState().setBottom(true, "problems");
                }}
                className="rounded border border-ide-border bg-ide-elevated px-4 py-1.5 text-[13px] font-medium text-ide-heading hover:bg-ide-hover"
              >
                View test results
              </button>
              <button
                autoFocus
                onClick={() => setSubmissionResult(null)}
                className="rounded bg-ide-accent px-4 py-1.5 text-[13px] font-medium text-white hover:bg-ide-accentHover"
              >
                Continue editing
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
