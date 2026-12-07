import { create } from "zustand";
import { api } from "./api";
import { pickEntrypoint, starterContentFor } from "./utils";
import type {
  EditorSettings,
  ExecutionJob,
  Submission,
  Task,
  TaskDetail,
  TaskTestInfo,
  TerminalLine,
  Toast,
  WorkspaceFile,
} from "./types";

export type SidePanel = "explorer" | "tasks" | "settings";
export type BottomTab = "terminal" | "output" | "problems";
export type SaveStatus = "saved" | "unsaved" | "saving" | "error";
export type BackendStatus = "checking" | "online" | "offline";

const SETTINGS_KEY = "codelab-settings";
const DEFAULT_SETTINGS: EditorSettings = {
  fontSize: 14,
  wordWrap: false,
  minimap: true,
  theme: "light",
  tabSize: 4,
};

function loadSettings(): EditorSettings {
  if (typeof window === "undefined") return DEFAULT_SETTINGS;
  try {
    const appTheme = window.localStorage.getItem("codelab-theme");
    const fallbackTheme: EditorSettings["theme"] =
      appTheme === "dark" ? "vs-dark" : "light";
    const raw = window.localStorage.getItem(SETTINGS_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<EditorSettings>;
      return {
        ...DEFAULT_SETTINGS,
        theme: parsed.theme ?? fallbackTheme,
        ...parsed,
      };
    }
    return { ...DEFAULT_SETTINGS, theme: fallbackTheme };
  } catch {
    /* ignore */
  }
  return DEFAULT_SETTINGS;
}

let toastSeq = 1;
let lineSeq = 1;

interface State {
  loading: boolean;
  loadError: string | null;
  backendStatus: BackendStatus;
  workerStatus: string | null;
  tasks: Task[];
  currentTask: TaskDetail | null;
  taskTests: TaskTestInfo[];
  workspaceId: string | null;
  files: WorkspaceFile[];
  openTabs: string[];
  activePath: string | null;
  dirty: Record<string, string>;
  saveStatus: SaveStatus;
  sidePanel: SidePanel;
  sidePanelOpen: boolean;
  instructionsOpen: boolean;
  bottomOpen: boolean;
  bottomTab: BottomTab;
  terminalLines: TerminalLine[];
  lastJob: ExecutionJob | null;
  submission: Submission | null;
  busy: "run" | "test" | "submit" | null;
  cursor: { line: number; column: number };
  settings: EditorSettings;
  toasts: Toast[];

  toast: (kind: Toast["kind"], message: string) => void;
  dismissToast: (id: number) => void;
  setSettings: (patch: Partial<EditorSettings>) => void;
  setSidePanel: (panel: SidePanel) => void;
  setInstructionsOpen: (open: boolean) => void;
  setBottom: (open: boolean, tab?: BottomTab) => void;
  setCursor: (line: number, column: number) => void;
  clearTerminal: () => void;
  checkHealth: () => Promise<void>;
  init: (workspaceId?: string, taskId?: string) => Promise<void>;
  selectTask: (taskId: string, workspaceOverride?: string) => Promise<void>;
  openFile: (path: string) => void;
  closeTab: (path: string) => void;
  setActive: (path: string) => void;
  editFile: (path: string, content: string) => void;
  contentOf: (path: string) => string;
  dirtyCount: () => number;
  saveActive: () => Promise<boolean>;
  saveAll: () => Promise<boolean>;
  createEntry: (path: string, isDirectory: boolean) => Promise<boolean>;
  renameEntry: (path: string, newPath: string) => Promise<boolean>;
  deleteEntry: (path: string) => Promise<boolean>;
  resetWorkspace: () => Promise<boolean>;
  runCode: () => Promise<void>;
  runTests: () => Promise<void>;
  submitTask: () => Promise<Submission | null>;
}

function errMessage(e: unknown): string {
  return e instanceof Error ? e.message : "Something went wrong";
}

export const useStore = create<State>((set, get) => {
  const pushLines = (lines: Array<{ kind: TerminalLine["kind"]; text: string }>) =>
    set((s) => ({
      terminalLines: [
        ...s.terminalLines.slice(-400),
        ...lines.map((l) => ({ id: lineSeq++, ...l })),
      ],
    }));

  const applyJobToTerminal = (job: ExecutionJob, command: string) => {
    const lines: Array<{ kind: TerminalLine["kind"]; text: string }> = [
      { kind: "cmd", text: `$ ${command}` },
    ];
    if (job.stdout) lines.push({ kind: "out", text: job.stdout.replace(/\n$/, "") });
    if (job.stderr) lines.push({ kind: "err", text: job.stderr.replace(/\n$/, "") });
    if (job.test_results) {
      const t = job.test_results;
      lines.push({
        kind: t.failed === 0 ? "success" : "err",
        text: `Tests: ${t.passed}/${t.total} passed, ${t.failed} failed, ${t.skipped} skipped`,
      });
    }
    lines.push({
      kind: job.status === "completed" ? "success" : "err",
      text: `[${job.status}] exit code ${job.exit_code ?? "—"} · ${Math.round(job.duration_ms)} ms · job ${job.id.slice(0, 8)}`,
    });
    pushLines(lines);
  };

  return {
    loading: true,
    loadError: null,
    backendStatus: "checking",
    workerStatus: null,
    tasks: [],
    currentTask: null,
    taskTests: [],
    workspaceId: null,
    files: [],
    openTabs: [],
    activePath: null,
    dirty: {},
    saveStatus: "saved",
    sidePanel: "explorer",
    sidePanelOpen: true,
    instructionsOpen: true,
    bottomOpen: true,
    bottomTab: "terminal",
    terminalLines: [
      { id: 0, kind: "info", text: "iWilignite CodeLab terminal — run code or tests to see output here." },
    ],
    lastJob: null,
    submission: null,
    busy: null,
    cursor: { line: 1, column: 1 },
    settings: loadSettings(),
    toasts: [],

    toast: (kind, message) => {
      const id = toastSeq++;
      set((s) => ({ toasts: [...s.toasts.slice(-4), { id, kind, message }] }));
      setTimeout(() => get().dismissToast(id), 4500);
    },
    dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),

    setSettings: (patch) => {
      const settings = { ...get().settings, ...patch };
      set({ settings });
      try {
        window.localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
      } catch {
        /* ignore */
      }
    },
    setSidePanel: (panel) =>
      set((s) =>
        s.sidePanel === panel && s.sidePanelOpen
          ? { sidePanelOpen: false }
          : { sidePanel: panel, sidePanelOpen: true },
      ),
    setInstructionsOpen: (open) => set({ instructionsOpen: open }),
    setBottom: (open, tab) =>
      set((s) => ({ bottomOpen: open, bottomTab: tab ?? s.bottomTab })),
    setCursor: (line, column) => set({ cursor: { line, column } }),
    clearTerminal: () => set({ terminalLines: [] }),

    checkHealth: async () => {
      try {
        const h = await api.health();
        set({ backendStatus: "online", workerStatus: h.worker });
      } catch {
        set({ backendStatus: "offline", workerStatus: null });
      }
    },

    init: async (workspaceId, taskId) => {
      set({ loading: true, loadError: null });
      try {
        const [, { tasks }] = await Promise.all([
          get().checkHealth(),
          api.listTasks(),
        ]);
        set({ tasks });
        // Assignment route: open the assigned task in the candidate's own
        // workspace (ownership enforced by the backend).
        const target =
          tasks.find((t) => t.id === taskId) ||
          tasks.find((t) => t.workspace_id === workspaceId) ||
          tasks[0];
        if (target) await get().selectTask(target.id, workspaceId);
        set({ loading: false });
      } catch (e) {
        set({ loading: false, loadError: errMessage(e), backendStatus: "offline" });
      }
    },

    selectTask: async (taskId, workspaceOverride) => {
      const detail = await api.getTask(taskId);
      const workspaceId = workspaceOverride || detail.workspace_id;
      const [{ files }, testsRes] = await Promise.all([
        api.listFiles(workspaceId),
        api.getTaskTests(taskId).catch(() => ({ tests: [] as TaskTestInfo[] })),
      ]);
      const filePaths = files.filter((f) => !f.is_directory).map((f) => f.path);
      const preferred =
        detail.starter_files.find((p) => filePaths.includes(p) && p.endsWith(".py")) ||
        filePaths.find((p) => p.endsWith(".py")) ||
        filePaths[0] ||
        null;
      set((s) => ({
        currentTask: detail,
        taskTests: testsRes.tests,
        workspaceId,
        files,
        openTabs: preferred ? [preferred] : [],
        activePath: preferred,
        dirty: {},
        saveStatus: "saved",
        lastJob: null,
        submission: null,
        tasks: s.tasks.map((t) =>
          t.id === detail.id
            ? { ...t, completion_status: detail.completion_status }
            : t,
        ),
      }));
      pushLines([{ kind: "info", text: `Opened task: ${detail.title} (workspace ${workspaceId})` }]);
    },

    openFile: (path) =>
      set((s) => ({
        openTabs: s.openTabs.includes(path) ? s.openTabs : [...s.openTabs, path],
        activePath: path,
      })),
    closeTab: (path) =>
      set((s) => {
        const openTabs = s.openTabs.filter((p) => p !== path);
        const activePath =
          s.activePath === path ? openTabs[openTabs.length - 1] ?? null : s.activePath;
        return { openTabs, activePath };
      }),
    setActive: (path) => set({ activePath: path }),

    editFile: (path, content) =>
      set((s) => {
        const saved = s.files.find((f) => f.path === path)?.content ?? "";
        const dirty = { ...s.dirty };
        if (content === saved) delete dirty[path];
        else dirty[path] = content;
        return {
          dirty,
          saveStatus: Object.keys(dirty).length > 0 ? "unsaved" : "saved",
        };
      }),

    contentOf: (path) => {
      const s = get();
      return s.dirty[path] ?? s.files.find((f) => f.path === path)?.content ?? "";
    },
    dirtyCount: () => Object.keys(get().dirty).length,

    saveActive: async () => {
      const { activePath, dirty, workspaceId } = get();
      if (!activePath || !workspaceId || !(activePath in dirty)) return true;
      set({ saveStatus: "saving" });
      try {
        const saved = await api.saveFile(workspaceId, activePath, dirty[activePath]);
        set((s) => {
          const d = { ...s.dirty };
          delete d[activePath];
          return {
            files: s.files.map((f) => (f.path === activePath ? { ...f, ...saved } : f)),
            dirty: d,
            saveStatus: Object.keys(d).length > 0 ? "unsaved" : "saved",
          };
        });
        return true;
      } catch (e) {
        set({ saveStatus: "error" });
        get().toast("error", `Save failed: ${errMessage(e)}`);
        return false;
      }
    },

    saveAll: async () => {
      const { dirty, workspaceId } = get();
      const paths = Object.keys(dirty);
      if (!workspaceId || paths.length === 0) return true;
      set({ saveStatus: "saving" });
      try {
        for (const path of paths) {
          const saved = await api.saveFile(workspaceId, path, dirty[path]);
          set((s) => {
            const d = { ...s.dirty };
            delete d[path];
            return {
              files: s.files.map((f) => (f.path === path ? { ...f, ...saved } : f)),
              dirty: d,
            };
          });
        }
        set({ saveStatus: "saved" });
        return true;
      } catch (e) {
        set({ saveStatus: "error" });
        get().toast("error", `Save failed: ${errMessage(e)}`);
        return false;
      }
    },

    createEntry: async (path, isDirectory) => {
      const { workspaceId } = get();
      if (!workspaceId) return false;
      try {
        const created = await api.createFile(
          workspaceId,
          path,
          isDirectory ? "" : starterContentFor(path),
          isDirectory,
        );
        set((s) => ({ files: [...s.files, created] }));
        if (!isDirectory) get().openFile(path);
        get().toast("success", `Created ${path}`);
        return true;
      } catch (e) {
        get().toast("error", errMessage(e));
        return false;
      }
    },

    renameEntry: async (path, newPath) => {
      const { workspaceId } = get();
      if (!workspaceId || path === newPath) return false;
      try {
        await api.renameFile(workspaceId, path, newPath);
        set((s) => {
          const remap = (p: string) =>
            p === path ? newPath : p.startsWith(`${path}/`) ? newPath + p.slice(path.length) : p;
          const dirty: Record<string, string> = {};
          Object.entries(s.dirty).forEach(([p, c]) => (dirty[remap(p)] = c));
          return {
            files: s.files.map((f) => ({ ...f, path: remap(f.path) })),
            openTabs: s.openTabs.map(remap),
            activePath: s.activePath ? remap(s.activePath) : null,
            dirty,
          };
        });
        get().toast("success", `Renamed to ${newPath}`);
        return true;
      } catch (e) {
        get().toast("error", errMessage(e));
        return false;
      }
    },

    deleteEntry: async (path) => {
      const { workspaceId } = get();
      if (!workspaceId) return false;
      try {
        await api.deleteFile(workspaceId, path);
        set((s) => {
          const gone = (p: string) => p === path || p.startsWith(`${path}/`);
          const openTabs = s.openTabs.filter((p) => !gone(p));
          const dirty = { ...s.dirty };
          Object.keys(dirty).forEach((p) => gone(p) && delete dirty[p]);
          return {
            files: s.files.filter((f) => !gone(f.path)),
            openTabs,
            activePath:
              s.activePath && gone(s.activePath)
                ? openTabs[openTabs.length - 1] ?? null
                : s.activePath,
            dirty,
            saveStatus: Object.keys(dirty).length > 0 ? "unsaved" : "saved",
          };
        });
        get().toast("success", `Deleted ${path}`);
        return true;
      } catch (e) {
        get().toast("error", errMessage(e));
        return false;
      }
    },

    resetWorkspace: async () => {
      const { workspaceId, currentTask } = get();
      if (!workspaceId) return false;
      try {
        const { files } = await api.resetWorkspace(workspaceId);
        const filePaths = files.filter((f) => !f.is_directory).map((f) => f.path);
        const preferred =
          currentTask?.starter_files.find((p) => filePaths.includes(p)) ||
          filePaths[0] ||
          null;
        set({
          files,
          dirty: {},
          saveStatus: "saved",
          openTabs: preferred ? [preferred] : [],
          activePath: preferred,
          lastJob: null,
          submission: null,
        });
        pushLines([{ kind: "info", text: "Workspace reset to starter files." }]);
        get().toast("success", "Workspace reset to starter files");
        return true;
      } catch (e) {
        get().toast("error", errMessage(e));
        return false;
      }
    },

    runCode: async () => {
      const { workspaceId, files, activePath, busy } = get();
      if (!workspaceId || busy) return;
      const entrypoint = pickEntrypoint(files, activePath);
      if (!entrypoint) {
        get().toast("error", "No Python file to run in this workspace.");
        return;
      }
      if (!(await get().saveAll())) return;
      set({ busy: "run", bottomOpen: true, bottomTab: "terminal" });
      pushLines([{ kind: "cmd", text: `$ python ${entrypoint}` }]);
      try {
        const job = await api.runCode(workspaceId, entrypoint);
        set({ lastJob: job });
        const lines: Array<{ kind: TerminalLine["kind"]; text: string }> = [];
        if (job.stdout) lines.push({ kind: "out", text: job.stdout.replace(/\n$/, "") });
        if (job.stderr) lines.push({ kind: "err", text: job.stderr.replace(/\n$/, "") });
        lines.push({
          kind: job.status === "completed" ? "success" : "err",
          text: `[${job.status}] exit code ${job.exit_code ?? "—"} · ${Math.round(job.duration_ms)} ms · job ${job.id.slice(0, 8)}`,
        });
        pushLines(lines);
        if (job.status !== "completed")
          get().toast("error", `Run ${job.status}. See terminal output.`);
      } catch (e) {
        pushLines([{ kind: "err", text: errMessage(e) }]);
        get().toast("error", errMessage(e));
      } finally {
        set({ busy: null });
      }
    },

    runTests: async () => {
      const { workspaceId, busy } = get();
      if (!workspaceId || busy) return;
      if (!(await get().saveAll())) return;
      set({ busy: "test", bottomOpen: true, bottomTab: "output" });
      try {
        const job = await api.runTests(workspaceId);
        set({ lastJob: job });
        applyJobToTerminal(job, "pytest (predefined test suite)");
        const t = job.test_results;
        if (t) {
          get().toast(
            t.failed === 0 ? "success" : "info",
            `Tests: ${t.passed}/${t.total} passed${t.failed ? `, ${t.failed} failed` : ""}`,
          );
          if (t.failed > 0) set({ bottomTab: "problems" });
        }
      } catch (e) {
        pushLines([{ kind: "err", text: errMessage(e) }]);
        get().toast("error", errMessage(e));
      } finally {
        set({ busy: null });
      }
    },

    submitTask: async () => {
      const { workspaceId, busy } = get();
      if (!workspaceId || busy) return null;
      if (!(await get().saveAll())) return null;
      set({ busy: "submit", bottomOpen: true, bottomTab: "output" });
      try {
        const submission = await api.submit(workspaceId);
        set((s) => ({
          submission,
          tasks: s.tasks.map((t) =>
            t.id === submission.task_id
              ? {
                  ...t,
                  completion_status:
                    submission.status === "completed" ? "completed" : "in_progress",
                }
              : t,
          ),
          currentTask: s.currentTask
            ? {
                ...s.currentTask,
                completion_status:
                  submission.status === "completed" ? "completed" : "in_progress",
              }
            : s.currentTask,
        }));
        pushLines([
          {
            kind: submission.status === "completed" ? "success" : "err",
            text: `Submission ${submission.id.slice(0, 8)}: ${submission.passed}/${submission.total} tests passed — ${submission.status}`,
          },
        ]);
        return submission;
      } catch (e) {
        get().toast("error", `Submission failed: ${errMessage(e)}`);
        return null;
      } finally {
        set({ busy: null });
      }
    },
  };
});
