import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

// --- Mock the API client (no live backend in tests) -------------------------
vi.mock("@/lib/api", () => ({
  API_URL: "http://localhost:8000",
  ApiError: class ApiError extends Error {
    status: number;
    constructor(message: string, status: number) {
      super(message);
      this.status = status;
    }
  },
  api: {
    health: vi.fn(),
    listTasks: vi.fn(),
    getTask: vi.fn(),
    getTaskTests: vi.fn(),
    listFiles: vi.fn(),
    saveFile: vi.fn(),
    createFile: vi.fn(),
    renameFile: vi.fn(),
    deleteFile: vi.fn(),
    resetWorkspace: vi.fn(),
    runCode: vi.fn(),
    runTests: vi.fn(),
    submit: vi.fn(),
  },
}));

// --- Mock Monaco with a textarea stub ---------------------------------------
vi.mock("@monaco-editor/react", () => ({
  default: ({
    value,
    onChange,
    path,
  }: {
    value: string;
    onChange: (v: string) => void;
    path: string;
  }) => (
    <textarea
      data-testid="monaco-editor"
      aria-label={`Editor for ${path}`}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    />
  ),
  loader: { config: vi.fn() },
}));
vi.mock("monaco-editor", () => ({}));

import { api } from "@/lib/api";
import { useStore } from "@/lib/store";
import Toolbar from "@/components/Toolbar";
import FileExplorer from "@/components/FileExplorer";
import EditorTabs from "@/components/EditorTabs";
import CodeEditor from "@/components/CodeEditor";
import BottomPanel from "@/components/BottomPanel";
import TaskList from "@/components/TaskList";
import TaskPanel from "@/components/TaskPanel";
import SettingsPanel from "@/components/SettingsPanel";
import Toasts from "@/components/Toasts";
import IdePage from "@/components/IdeWorkspace";
import {
  completedSubmission,
  detail1,
  detail2,
  files1,
  runJob,
  task1,
  task2,
  task3,
  testJob,
} from "./fixtures";

type MockFn = ReturnType<typeof vi.fn>;
const mockApi = api as unknown as Record<string, MockFn>;

function resetStore() {
  useStore.setState({
    loading: false,
    loadError: null,
    backendStatus: "online",
    workerStatus: "ok",
    tasks: [task1, task2, task3],
    currentTask: detail1,
    taskTests: [
      { name: "test_create_task", description: "creates a task" },
      { name: "test_filter_tasks", description: "filters by status" },
    ],
    workspaceId: "ws-task-1",
    files: files1,
    openTabs: ["main.py"],
    activePath: "main.py",
    dirty: {},
    saveStatus: "saved",
    sidePanel: "explorer",
    sidePanelOpen: true,
    instructionsOpen: true,
    bottomOpen: true,
    bottomTab: "terminal",
    terminalLines: [],
    lastJob: null,
    submission: null,
    busy: null,
    cursor: { line: 1, column: 1 },
    settings: { fontSize: 14, wordWrap: false, minimap: true, theme: "vs-dark", tabSize: 4 },
    toasts: [],
  });
}

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  resetStore();
  mockApi.health.mockResolvedValue({ status: "ok", service: "backend", version: "1.0.0", worker: "ok" });
  mockApi.listTasks.mockResolvedValue({ tasks: [task1, task2, task3] });
  mockApi.getTask.mockImplementation(async (id: string) => (id === "task-2" ? detail2 : detail1));
  mockApi.getTaskTests.mockResolvedValue({
    task_id: "task-1",
    test_count: 2,
    tests: [
      { name: "test_create_task", description: "creates a task" },
      { name: "test_filter_tasks", description: "filters by status" },
    ],
  });
  mockApi.listFiles.mockResolvedValue({ workspace_id: "ws-task-1", files: files1 });
  mockApi.saveFile.mockImplementation(async (_ws: string, path: string, content: string) => ({
    path,
    content,
    is_directory: false,
    updated_at: null,
  }));
  mockApi.createFile.mockImplementation(
    async (_ws: string, path: string, content: string, is_directory: boolean) => ({
      path,
      content,
      is_directory,
      updated_at: null,
    }),
  );
  mockApi.renameFile.mockResolvedValue({ path: "renamed.py", content: "", is_directory: false, updated_at: null });
  mockApi.deleteFile.mockResolvedValue({ deleted: "main.py" });
  mockApi.resetWorkspace.mockResolvedValue({ workspace_id: "ws-task-1", files: files1 });
  mockApi.runCode.mockResolvedValue(runJob);
  mockApi.runTests.mockResolvedValue(testJob);
  mockApi.submit.mockResolvedValue(completedSubmission);
});

describe("Toolbar", () => {
  it("renders app name, current task, language and action buttons", () => {
    render(<Toolbar onSubmitRequest={() => {}} />);
    expect(screen.getByText(/iWilignite/)).toBeInTheDocument();
    expect(screen.getByText("Debug the Task Management Service")).toBeInTheDocument();
    expect(screen.getByText("Python")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Run Code/ })).toBeEnabled();
    expect(screen.getByRole("button", { name: /Run Tests/ })).toBeEnabled();
    expect(screen.getByRole("button", { name: /Submit Task/ })).toBeEnabled();
    // Nothing dirty yet -> Save disabled, status shows Saved
    expect(screen.getByRole("button", { name: /Save/ })).toBeDisabled();
    expect(screen.getByText("Saved")).toBeInTheDocument();
  });

  it("save workflow: editing enables Save and persists via the API", async () => {
    const user = userEvent.setup();
    render(
      <>
        <Toolbar onSubmitRequest={() => {}} />
        <Toasts />
      </>,
    );
    useStore.getState().editFile("main.py", "print('changed')\n");
    expect(await screen.findByText("Unsaved (1)")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Save/ }));
    await waitFor(() =>
      expect(mockApi.saveFile).toHaveBeenCalledWith("ws-task-1", "main.py", "print('changed')\n"),
    );
    expect(useStore.getState().dirty).toEqual({});
    expect(await screen.findByText("All changes saved")).toBeInTheDocument();
  });

  it("shows an error toast when saving fails", async () => {
    const user = userEvent.setup();
    mockApi.saveFile.mockRejectedValue(new Error("disk full"));
    render(
      <>
        <Toolbar onSubmitRequest={() => {}} />
        <Toasts />
      </>,
    );
    useStore.getState().editFile("main.py", "x = 1\n");
    await user.click(await screen.findByRole("button", { name: /Save/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Save failed: disk full");
    expect(useStore.getState().dirty).toHaveProperty("main.py");
  });
});

describe("FileExplorer", () => {
  it("renders the nested tree and opens a file on click", async () => {
    const user = userEvent.setup();
    render(<FileExplorer />);
    expect(screen.getByText("main.py")).toBeInTheDocument();
    expect(screen.getByText("app")).toBeInTheDocument();
    expect(screen.getByText("models.py")).toBeInTheDocument();
    await user.click(screen.getByText("task_service.py"));
    expect(useStore.getState().activePath).toBe("task_service.py");
    expect(useStore.getState().openTabs).toContain("task_service.py");
  });

  it("creates a file through the inline input and opens it", async () => {
    const user = userEvent.setup();
    render(<FileExplorer />);
    await user.click(screen.getByRole("button", { name: "New file" }));
    const input = await screen.findByLabelText(/File name/);
    await user.type(input, "helper.py{Enter}");
    await waitFor(() =>
      expect(mockApi.createFile).toHaveBeenCalledWith(
        "ws-task-1",
        "helper.py",
        expect.any(String),
        false,
      ),
    );
    expect(await screen.findByText("helper.py")).toBeInTheDocument();
    expect(useStore.getState().activePath).toBe("helper.py");
  });

  it("rejects path traversal names without calling the API", async () => {
    const user = userEvent.setup();
    render(
      <>
        <FileExplorer />
        <Toasts />
      </>,
    );
    await user.click(screen.getByRole("button", { name: "New file" }));
    const input = await screen.findByLabelText(/File name/);
    await user.type(input, "../evil.py{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent(/must not contain/);
    expect(mockApi.createFile).not.toHaveBeenCalled();
  });

  it("deletes a file after confirmation", async () => {
    const user = userEvent.setup();
    render(<FileExplorer />);
    await user.click(screen.getByRole("button", { name: "Delete README.md" }));
    const dialog = await screen.findByRole("dialog", { name: /Delete file/ });
    await user.click(within(dialog).getByRole("button", { name: "Delete" }));
    await waitFor(() =>
      expect(mockApi.deleteFile).toHaveBeenCalledWith("ws-task-1", "README.md"),
    );
    await waitFor(() => expect(screen.queryByText("README.md")).not.toBeInTheDocument());
  });

  it("shows a dirty indicator for unsaved files", () => {
    useStore.getState().editFile("main.py", "changed\n");
    render(<FileExplorer />);
    expect(screen.getByLabelText("Unsaved changes")).toBeInTheDocument();
  });
});

describe("EditorTabs and CodeEditor", () => {
  it("switches tabs and closes them", async () => {
    const user = userEvent.setup();
    useStore.setState({ openTabs: ["main.py", "README.md"], activePath: "main.py" });
    render(<EditorTabs />);
    await user.click(screen.getByText("README.md"));
    expect(useStore.getState().activePath).toBe("README.md");
    await user.click(screen.getByRole("button", { name: "Close README.md" }));
    expect(useStore.getState().openTabs).toEqual(["main.py"]);
    expect(useStore.getState().activePath).toBe("main.py");
  });

  it("typing in the editor marks the file dirty", async () => {
    const user = userEvent.setup();
    render(<CodeEditor />);
    const editor = screen.getByTestId("monaco-editor");
    expect(editor).toHaveValue("print('hello')\n");
    await user.type(editor, "x");
    expect(useStore.getState().dirty["main.py"]).toContain("x");
    expect(useStore.getState().saveStatus).toBe("unsaved");
  });

  it("shows the empty state when no file is open", () => {
    useStore.setState({ openTabs: [], activePath: null });
    render(<CodeEditor />);
    expect(screen.getByText(/Select a file/)).toBeInTheDocument();
  });
});

describe("Run / test / submit workflows", () => {
  it("run code saves dirty files, calls the API and shows stdout in the terminal", async () => {
    const user = userEvent.setup();
    render(
      <>
        <Toolbar onSubmitRequest={() => {}} />
        <BottomPanel />
      </>,
    );
    useStore.getState().editFile("main.py", "print('hello from main')\n");
    await user.click(screen.getByRole("button", { name: /Run Code/ }));
    await waitFor(() =>
      expect(mockApi.runCode).toHaveBeenCalledWith("ws-task-1", "main.py"),
    );
    expect(mockApi.saveFile).toHaveBeenCalled();
    expect(await screen.findByText(/hello from main/)).toBeInTheDocument();
    expect(screen.getByText(/\$ python main\.py/)).toBeInTheDocument();
    expect(screen.getByText(/\[completed\] exit code 0/)).toBeInTheDocument();
  });

  it("run tests shows the summary, progress and failing test in Problems", async () => {
    const user = userEvent.setup();
    render(
      <>
        <Toolbar onSubmitRequest={() => {}} />
        <BottomPanel />
        <Toasts />
      </>,
    );
    await user.click(screen.getByRole("button", { name: /Run Tests/ }));
    await waitFor(() => expect(mockApi.runTests).toHaveBeenCalledWith("ws-task-1"));
    // Failures auto-open the Problems tab
    expect(await screen.findByText("test_filter_tasks")).toBeInTheDocument();
    expect(screen.getByText(/AssertionError/)).toBeInTheDocument();
    expect(await screen.findByText("Tests: 2/3 passed, 1 failed")).toBeInTheDocument();
    // Output tab has the structured summary
    await user.click(screen.getByRole("button", { name: /Output/ }));
    expect(screen.getByText("2/3 tests passed")).toBeInTheDocument();
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "67");
  });

  it("submit records the submission and marks the task completed", async () => {
    render(<TaskList />);
    const submission = await useStore.getState().submitTask();
    expect(mockApi.submit).toHaveBeenCalledWith("ws-task-1");
    expect(submission?.status).toBe("completed");
    expect(useStore.getState().tasks[0].completion_status).toBe("completed");
    expect(await screen.findByText("completed")).toBeInTheDocument();
  });

  it("clearing the terminal empties it", async () => {
    const user = userEvent.setup();
    useStore.setState({
      terminalLines: [{ id: 1, kind: "out", text: "some output" }],
    });
    render(<BottomPanel />);
    expect(screen.getByText("some output")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Clear terminal" }));
    expect(screen.getByText(/Terminal cleared/)).toBeInTheDocument();
  });
});

describe("TaskList and TaskPanel", () => {
  it("lists all three tasks and switches workspace on selection", async () => {
    const user = userEvent.setup();
    render(<TaskList />);
    expect(screen.getByText("Debug the Task Management Service")).toBeInTheDocument();
    expect(screen.getByText("Build a Notes REST API")).toBeInTheDocument();
    await user.click(screen.getByText("Build a Smart Task Search and Filtering Feature"));
    await waitFor(() => expect(mockApi.getTask).toHaveBeenCalledWith("task-2"));
    await waitFor(() =>
      expect(useStore.getState().currentTask?.id).toBe("task-2"),
    );
    expect(useStore.getState().workspaceId).toBe("ws-task-2");
  });

  it("task panel shows requirements, criteria, instructions and tests", () => {
    render(<TaskPanel />);
    expect(screen.getByText("Fix filtering")).toBeInTheDocument();
    expect(screen.getByText("All tests pass")).toBeInTheDocument();
    expect(screen.getByText("test_create_task")).toBeInTheDocument();
    expect(screen.getByText(/creates a task/)).toBeInTheDocument();
    // Markdown instructions rendered
    expect(screen.getByRole("heading", { name: "Debug the service" })).toBeInTheDocument();
  });
});

describe("SettingsPanel", () => {
  it("updates settings and persists them to localStorage", async () => {
    const user = userEvent.setup();
    render(<SettingsPanel />);
    await user.click(screen.getByLabelText("Word wrap"));
    expect(useStore.getState().settings.wordWrap).toBe(true);
    expect(JSON.parse(localStorage.getItem("codelab-settings") || "{}").wordWrap).toBe(true);
    await user.selectOptions(screen.getByLabelText("Editor theme"), "light");
    expect(useStore.getState().settings.theme).toBe("light");
  });
});

describe("IdePage (full IDE)", () => {
  it("loads tasks from the backend and renders the IDE", async () => {
    useStore.setState({ loading: true, currentTask: null, files: [], openTabs: [], activePath: null });
    render(<IdePage />);
    expect(screen.getByText(/Loading iWilignite CodeLab/)).toBeInTheDocument();
    expect(
      (await screen.findAllByText("Debug the Task Management Service")).length,
    ).toBeGreaterThan(0);
    expect((await screen.findAllByText("task_service.py")).length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: /Submit Task/ })).toBeInTheDocument();
  });

  it("submit flow: confirm dialog, then result dialog with pass count", async () => {
    const user = userEvent.setup();
    render(<IdePage />);
    await screen.findAllByText("Debug the Task Management Service");
    await user.click(screen.getByRole("button", { name: /Submit Task/ }));
    const confirm = await screen.findByRole("dialog", { name: "Submit task?" });
    await user.click(within(confirm).getByRole("button", { name: "Submit" }));
    const result = await screen.findByRole("dialog", { name: "Submission result" });
    expect(within(result).getByText("Task completed")).toBeInTheDocument();
    expect(within(result).getByText(/10\/10/)).toBeInTheDocument();
    expect(mockApi.submit).toHaveBeenCalledWith("ws-task-1");
  });

  it("shows a backend-unreachable error state with retry", async () => {
    mockApi.listTasks.mockRejectedValue(
      new Error("Cannot reach the backend at http://localhost:8000. Is it running on port 8000?"),
    );
    useStore.setState({ loading: true });
    render(<IdePage />);
    expect(await screen.findByText("Cannot reach the backend")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Retry connection/ })).toBeInTheDocument();
  });
});
