"use client";
import { useMemo, useState } from "react";
import {
  Ban,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  CircleAlert,
  Eraser,
  MinusCircle,
  X,
  XCircle,
} from "lucide-react";
import { useStore, type BottomTab } from "@/lib/store";
import { cx, formatDuration, parseProblems } from "@/lib/utils";
import { FileIcon } from "./FileExplorer";

const TABS: Array<{ id: BottomTab; label: string }> = [
  { id: "terminal", label: "Terminal" },
  { id: "output", label: "Output" },
  { id: "problems", label: "Problems" },
];

export default function BottomPanel() {
  const bottomTab = useStore((s) => s.bottomTab);
  const setBottom = useStore((s) => s.setBottom);
  const terminalLines = useStore((s) => s.terminalLines);
  const clearTerminal = useStore((s) => s.clearTerminal);
  const lastJob = useStore((s) => s.lastJob);
  const submission = useStore((s) => s.submission);
  const files = useStore((s) => s.files);
  const openFile = useStore((s) => s.openFile);
  const busy = useStore((s) => s.busy);
  const [expandedTest, setExpandedTest] = useState<string | null>(null);

  const testResults = submission?.test_results ?? lastJob?.test_results ?? null;
  const failedTests = (testResults?.tests ?? []).filter((t) => t.status === "failed");
  const stderrProblems = useMemo(
    () => (lastJob ? parseProblems(lastJob.stderr) : []),
    [lastJob],
  );
  const validationError =
    testResults?.valid === false ? testResults.validation_error : null;
  const problemCount =
    failedTests.length +
    (failedTests.length === 0 ? stderrProblems.length : 0) +
    (validationError ? 1 : 0);

  const matchWorkspaceFile = (file: string | null): string | null => {
    if (!file) return null;
    const normalized = file.replace(/\\/g, "/");
    const exact = files.find((f) => !f.is_directory && normalized.endsWith(f.path));
    if (exact) return exact.path;
    const base = normalized.split("/").pop();
    const byBase = files.filter((f) => !f.is_directory && f.path.split("/").pop() === base);
    return byBase.length === 1 ? byBase[0].path : null;
  };

  return (
    <section className="flex h-full flex-col border-t border-ide-border bg-ide-panel" aria-label="Bottom panel">
      <div className="flex h-9 shrink-0 items-center gap-1 border-b border-ide-border px-2">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setBottom(true, tab.id)}
            aria-pressed={bottomTab === tab.id}
            className={cx(
              "flex items-center gap-1.5 rounded px-2.5 py-1 text-2xs font-semibold uppercase tracking-wider",
              bottomTab === tab.id
                ? "text-ide-heading shadow-[inset_0_-2px_0_rgb(var(--ide-link))]"
                : "text-ide-muted hover:text-ide-heading",
            )}
          >
            {tab.label}
            {tab.id === "problems" && problemCount > 0 && (
              <span className="rounded-full bg-red-600 px-1.5 text-[10px] font-semibold normal-case text-white">
                {problemCount}
              </span>
            )}
            {tab.id === "output" && testResults && (
              <span
                className={cx(
                  "rounded-full px-1.5 text-[10px] font-semibold normal-case",
                  testResults.failed === 0 ? "bg-ide-success/15 text-ide-success" : "bg-ide-error/15 text-ide-error",
                )}
              >
                {testResults.passed}/{testResults.total}
              </span>
            )}
          </button>
        ))}
        <div className="flex-1" />
        {busy && <span className="text-2xs text-ide-muted">{busy === "run" ? "Running…" : busy === "test" ? "Running tests…" : "Submitting…"}</span>}
        {bottomTab === "terminal" && (
          <button
            onClick={clearTerminal}
            title="Clear terminal"
            aria-label="Clear terminal"
            className="rounded p-1 text-ide-muted hover:bg-ide-hover hover:text-ide-heading"
          >
            <Eraser size={15} />
          </button>
        )}
        <button
          onClick={() => setBottom(false)}
          title="Close panel (Ctrl+`)"
          aria-label="Close panel"
          className="rounded p-1 text-ide-muted hover:bg-ide-hover hover:text-ide-heading"
        >
          <X size={15} />
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {bottomTab === "terminal" && (
          <div className="p-3 font-mono text-[12.5px] leading-relaxed" data-testid="terminal">
            {terminalLines.length === 0 ? (
              <p className="font-sans text-[13px] text-ide-muted">
                Terminal cleared. Run code (Ctrl+Enter) or tests (Ctrl+Shift+Enter) to see output.
              </p>
            ) : (
              terminalLines.map((line) => (
                <pre
                  key={line.id}
                  className={cx(
                    "whitespace-pre-wrap break-words",
                    line.kind === "cmd" && "font-semibold text-ide-heading",
                    line.kind === "out" && "text-ide-text",
                    line.kind === "err" && "text-ide-error",
                    line.kind === "info" && "text-ide-muted",
                    line.kind === "success" && "text-ide-success",
                  )}
                >
                  {line.text}
                </pre>
              ))
            )}
          </div>
        )}

        {bottomTab === "output" && (
          <div className="p-3" data-testid="output-panel">
            {!lastJob && !submission ? (
              <p className="text-[13px] text-ide-muted">
                No execution yet. Use Run Code or Run Tests — structured results will appear here.
              </p>
            ) : (
              <div className="space-y-3">
                {lastJob && (
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px]">
                    <span className="flex items-center gap-1.5">
                      {lastJob.status === "completed" ? (
                        <CheckCircle2 size={15} className="text-ide-success" />
                      ) : (
                        <XCircle size={15} className="text-ide-error" />
                      )}
                      <strong className="capitalize text-ide-heading">{lastJob.status}</strong>
                    </span>
                    <span className="text-ide-muted">mode: {lastJob.mode}</span>
                    <span className="text-ide-muted">exit code: {lastJob.exit_code ?? "—"}</span>
                    <span className="text-ide-muted">duration: {formatDuration(lastJob.duration_ms)}</span>
                    <span className="font-mono text-2xs text-ide-faint">job {lastJob.id}</span>
                  </div>
                )}

                {testResults && (
                  <div className="rounded border border-ide-border bg-ide-code p-3">
                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[13px]">
                      <span className="font-semibold text-ide-heading">
                        {testResults.passed}/{testResults.total} tests passed
                      </span>
                      <span className="text-ide-success">{testResults.passed} passed</span>
                      <span className={testResults.failed > 0 ? "text-ide-error" : "text-ide-muted"}>
                        {testResults.failed} failed
                      </span>
                      <span className="text-ide-muted">{testResults.skipped} skipped</span>
                      <span className="text-ide-muted">{formatDuration(testResults.duration_ms)}</span>
                    </div>
                    <div
                      className="mt-2 h-2 overflow-hidden rounded-full bg-ide-elevated"
                      role="progressbar"
                      aria-valuenow={testResults.total ? Math.round((testResults.passed / testResults.total) * 100) : 0}
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-label="Test pass rate"
                    >
                      <div
                        className={cx("h-full transition-all", testResults.failed === 0 ? "bg-ide-success" : "bg-ide-warning")}
                        style={{
                          width: `${testResults.total ? (testResults.passed / testResults.total) * 100 : 0}%`,
                        }}
                      />
                    </div>
                    <ul className="mt-3 divide-y divide-ide-border">
                      {testResults.tests.map((t) => {
                        const expanded = expandedTest === t.name;
                        return (
                          <li key={t.name}>
                            <button
                              className="flex w-full items-center gap-2 py-1.5 text-left text-[13px] hover:bg-ide-hover"
                              onClick={() => setExpandedTest(expanded ? null : t.name)}
                              aria-expanded={expanded}
                            >
                              {t.status === "passed" ? (
                                <CheckCircle2 size={15} className="shrink-0 text-ide-success" />
                              ) : t.status === "skipped" ? (
                                <MinusCircle size={15} className="shrink-0 text-ide-muted" />
                              ) : (
                                <XCircle size={15} className="shrink-0 text-ide-error" />
                              )}
                              <span className="min-w-0 flex-1 truncate font-mono text-[12.5px] text-ide-text">{t.name}</span>
                              <span className={cx("text-2xs font-medium", t.status === "passed" ? "text-ide-success" : t.status === "skipped" ? "text-ide-muted" : "text-ide-error")}>
                                {t.status}
                              </span>
                              <span className="w-16 text-right text-2xs text-ide-faint">{formatDuration(t.duration_ms)}</span>
                              {t.message ? (
                                expanded ? <ChevronDown size={14} className="text-ide-muted" /> : <ChevronRight size={14} className="text-ide-muted" />
                              ) : (
                                <span className="w-[14px]" />
                              )}
                            </button>
                            {expanded && t.message && (
                              <pre className="mb-2 ml-6 whitespace-pre-wrap break-words rounded border border-ide-error/25 bg-ide-error/10 p-2.5 font-mono text-[12px] leading-relaxed text-ide-error">
                                {t.message}
                              </pre>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                )}

                {lastJob?.stdout && (
                  <div>
                    <h4 className="mb-1 text-2xs font-semibold uppercase tracking-wider text-ide-muted">stdout</h4>
                    <pre className="whitespace-pre-wrap break-words rounded border border-ide-border bg-ide-code p-3 font-mono text-[12.5px] leading-relaxed text-ide-text">
                      {lastJob.stdout}
                    </pre>
                  </div>
                )}
                {lastJob?.stderr && (
                  <div>
                    <h4 className="mb-1 text-2xs font-semibold uppercase tracking-wider text-ide-muted">stderr</h4>
                    <pre className="whitespace-pre-wrap break-words rounded border border-ide-error/40 bg-ide-code p-3 font-mono text-[12.5px] leading-relaxed text-ide-error">
                      {lastJob.stderr}
                    </pre>
                  </div>
                )}
              </div>
            )}
          </div>
        )}

        {bottomTab === "problems" && (
          <div className="p-3" data-testid="problems-panel">
            {problemCount === 0 ? (
              <p className="flex items-center gap-2 text-[13px] text-ide-muted">
                <CheckCircle2 size={15} className="text-ide-success" />
                No problems detected. Failing tests and runtime errors will appear here.
              </p>
            ) : (
              <ul className="space-y-1.5">
                {validationError && (
                  <li className="rounded border border-ide-error/50 bg-ide-code px-3 py-2">
                    <div className="flex items-center gap-2 text-[13px]">
                      <Ban size={15} className="shrink-0 text-ide-error" />
                      <span className="text-ide-text">
                        Test results rejected: {validationError}
                      </span>
                    </div>
                  </li>
                )}
                {failedTests.map((t) => (
                  <li key={t.name} className="rounded border border-ide-border bg-ide-code px-3 py-2">
                    <div className="flex items-center gap-2 text-[13px]">
                      <XCircle size={15} className="shrink-0 text-ide-error" />
                      <span className="font-mono text-[12.5px] text-ide-heading">{t.name}</span>
                      <span className="text-2xs text-ide-error">test failed</span>
                    </div>
                    {t.message && (
                      <pre className="mt-1.5 whitespace-pre-wrap break-words pl-6 font-mono text-[12px] leading-relaxed text-ide-error">
                        {t.message}
                      </pre>
                    )}
                  </li>
                ))}
                {failedTests.length === 0 &&
                  stderrProblems.map((p, idx) => {
                    const target = matchWorkspaceFile(p.file);
                    return (
                      <li key={idx} className="rounded border border-ide-border bg-ide-code px-3 py-2">
                        <div className="flex flex-wrap items-center gap-2 text-[13px]">
                          <CircleAlert size={15} className="shrink-0 text-ide-error" />
                          <span className="text-ide-text">{p.message}</span>
                          {p.file && (
                            target ? (
                              <button
                                onClick={() => openFile(target)}
                                className="flex items-center gap-1 font-mono text-[12px] text-ide-link hover:underline"
                                title={`Open ${target}`}
                              >
                                <FileIcon path={target} /> {target}
                                {p.line ? `:${p.line}` : ""}
                              </button>
                            ) : (
                              <span className="font-mono text-[12px] text-ide-muted">
                                {p.file}
                                {p.line ? `:${p.line}` : ""}
                              </span>
                            )
                          )}
                        </div>
                      </li>
                    );
                  })}
              </ul>
            )}
            {lastJob?.status === "timeout" && (
              <p className="mt-2 flex items-center gap-2 text-[13px] text-ide-warning">
                <Ban size={15} /> Execution timed out — check for infinite loops or very slow code.
              </p>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
