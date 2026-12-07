"use client";
/**
 * Monaco editor, bundled locally (no CDN).
 *
 * @monaco-editor/react loads Monaco from a CDN by default. For offline /
 * Docker use we hand it the locally installed `monaco-editor` package via
 * loader.config({ monaco }) and register web workers through
 * MonacoEnvironment so language services (JSON/CSS/HTML/TS) run off the
 * main thread. This component is only ever loaded client-side
 * (next/dynamic with ssr:false from app/page.tsx).
 */
import { useEffect, useRef } from "react";
import Editor, { loader, type OnMount } from "@monaco-editor/react";
import * as monaco from "monaco-editor";
import { FileCode2 } from "lucide-react";
import { useStore } from "@/lib/store";
import { languageForPath } from "@/lib/utils";
import { useTheme } from "./ThemeProvider";

if (typeof window !== "undefined") {
  const globalSelf = self as unknown as {
    MonacoEnvironment?: { getWorker: (_: string, label: string) => Worker };
  };
  if (!globalSelf.MonacoEnvironment) {
    globalSelf.MonacoEnvironment = {
      getWorker(_workerId: string, label: string) {
        if (label === "json")
          return new Worker(
            new URL("monaco-editor/esm/vs/language/json/json.worker.js", import.meta.url),
            { type: "module" },
          );
        if (label === "css" || label === "scss" || label === "less")
          return new Worker(
            new URL("monaco-editor/esm/vs/language/css/css.worker.js", import.meta.url),
            { type: "module" },
          );
        if (label === "html" || label === "handlebars" || label === "razor")
          return new Worker(
            new URL("monaco-editor/esm/vs/language/html/html.worker.js", import.meta.url),
            { type: "module" },
          );
        if (label === "typescript" || label === "javascript")
          return new Worker(
            new URL("monaco-editor/esm/vs/language/typescript/ts.worker.js", import.meta.url),
            { type: "module" },
          );
        return new Worker(
          new URL("monaco-editor/esm/vs/editor/editor.worker.js", import.meta.url),
          { type: "module" },
        );
      },
    };
  }
  loader.config({ monaco });
}

export default function CodeEditor() {
  const activePath = useStore((s) => s.activePath);
  const dirty = useStore((s) => s.dirty);
  const files = useStore((s) => s.files);
  const settings = useStore((s) => s.settings);
  const editFile = useStore((s) => s.editFile);
  const setCursor = useStore((s) => s.setCursor);
  const saveActive = useStore((s) => s.saveActive);
  const runCode = useStore((s) => s.runCode);
  const runTests = useStore((s) => s.runTests);
  const toast = useStore((s) => s.toast);
  const { theme } = useTheme();
  const monacoRef = useRef<typeof monaco | null>(null);

  const resolvedTheme =
    settings.theme === "hc-black"
      ? "hc-black"
      : theme === "dark"
        ? "vs-dark"
        : "light";

  useEffect(() => {
    monacoRef.current?.editor?.setTheme?.(resolvedTheme);
  }, [resolvedTheme]);

  if (!activePath) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-3 bg-ide-editor px-6 text-center">
        <FileCode2 size={56} strokeWidth={1} className="text-ide-faint" />
        <p className="text-[15px] text-ide-muted">Select a file from the explorer to start editing.</p>
        <ul className="space-y-1 text-[13px] text-ide-faint">
          <li><kbd className="font-mono text-ide-muted">Ctrl+S</kbd> save · <kbd className="font-mono text-ide-muted">Ctrl+Enter</kbd> run code</li>
          <li><kbd className="font-mono text-ide-muted">Ctrl+Shift+Enter</kbd> run tests · <kbd className="font-mono text-ide-muted">Ctrl+`</kbd> toggle panel</li>
        </ul>
      </div>
    );
  }

  const value =
    dirty[activePath] ?? files.find((f) => f.path === activePath)?.content ?? "";

  const handleMount: OnMount = (editor, monacoInstance) => {
    monacoRef.current = monacoInstance;
    monacoInstance.editor?.setTheme?.(resolvedTheme);
    editor.onDidChangeCursorPosition((e) =>
      setCursor(e.position.lineNumber, e.position.column),
    );
    // Editor-scoped shortcuts (the page-level handler also covers focus
    // outside the editor; Monaco's built-in Ctrl+F / Ctrl+H find & replace
    // are left untouched).
    editor.addCommand(monacoInstance.KeyMod.CtrlCmd | monacoInstance.KeyCode.KeyS, () => {
      void saveActive().then((ok) => ok && toast("success", `Saved ${activePath}`));
    });
    editor.addCommand(monacoInstance.KeyMod.CtrlCmd | monacoInstance.KeyCode.Enter, () => {
      void runCode();
    });
    editor.addCommand(
      monacoInstance.KeyMod.CtrlCmd | monacoInstance.KeyMod.Shift | monacoInstance.KeyCode.Enter,
      () => {
        void runTests();
      },
    );
    editor.focus();
  };

  return (
    <div className="min-h-0 flex-1 bg-ide-editor" data-testid="code-editor">
      <Editor
        key={activePath}
        path={activePath}
        language={languageForPath(activePath)}
        value={value}
        theme={resolvedTheme}
        onChange={(v) => editFile(activePath, v ?? "")}
        onMount={handleMount}
        loading={<div className="p-4 text-[13px] text-ide-muted">Loading editor…</div>}
        options={{
          fontSize: settings.fontSize,
          fontFamily: "'JetBrains Mono', 'Cascadia Code', Consolas, monospace",
          tabSize: settings.tabSize,
          insertSpaces: true,
          detectIndentation: false,
          wordWrap: settings.wordWrap ? "on" : "off",
          minimap: { enabled: settings.minimap },
          lineNumbers: "on",
          folding: true,
          bracketPairColorization: { enabled: true },
          matchBrackets: "always",
          autoIndent: "advanced",
          formatOnPaste: false,
          scrollBeyondLastLine: false,
          renderWhitespace: "selection",
          smoothScrolling: true,
          cursorBlinking: "smooth",
          padding: { top: 10 },
          quickSuggestions: true,
          suggestOnTriggerCharacters: true,
          parameterHints: { enabled: true },
        }}
      />
    </div>
  );
}
