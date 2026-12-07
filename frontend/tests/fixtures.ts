import type {
  ExecutionJob,
  Submission,
  Task,
  TaskDetail,
  WorkspaceFile,
} from "@/lib/types";

export const task1: Task = {
  id: "task-1",
  slug: "task-1-debugging",
  title: "Debug the Task Management Service",
  difficulty: "Intermediate",
  language: "Python",
  description: "Fix the bugs in the task management service.",
  requirements: ["Fix filtering", "Validate status"],
  acceptance_criteria: ["All tests pass"],
  test_count: 10,
  workspace_id: "ws-task-1",
  completion_status: "not_started",
};

export const task2: Task = {
  ...task1,
  id: "task-2",
  slug: "task-2-feature",
  title: "Build a Smart Task Search and Filtering Feature",
  test_count: 12,
  workspace_id: "ws-task-2",
};

export const task3: Task = {
  ...task1,
  id: "task-3",
  slug: "task-3-api-development",
  title: "Build a Notes REST API",
  difficulty: "Intermediate to Advanced",
  language: "Python / FastAPI",
  test_count: 12,
  workspace_id: "ws-task-3",
};

export const detail1: TaskDetail = {
  ...task1,
  instructions: "# Debug the service\n\nFix **filtering** and run `pytest`.",
  starter_files: ["main.py", "task_service.py", "README.md"],
};

export const detail2: TaskDetail = {
  ...task2,
  instructions: "# Search feature\n\nImplement search.",
  starter_files: ["main.py"],
};

export const files1: WorkspaceFile[] = [
  { path: "main.py", content: "print('hello')\n", is_directory: false, updated_at: null },
  { path: "task_service.py", content: "class TaskService:\n    pass\n", is_directory: false, updated_at: null },
  { path: "README.md", content: "# Task 1\n", is_directory: false, updated_at: null },
  { path: "app", content: "", is_directory: true, updated_at: null },
  { path: "app/models.py", content: "class Task:\n    pass\n", is_directory: false, updated_at: null },
  { path: "app/config.json", content: "{}\n", is_directory: false, updated_at: null },
];

export const runJob: ExecutionJob = {
  id: "job-run-1",
  workspace_id: "ws-task-1",
  task_id: "task-1",
  mode: "run",
  status: "completed",
  stdout: "hello from main\n",
  stderr: "",
  exit_code: 0,
  duration_ms: 42,
  created_at: "2026-12-05T00:00:00Z",
  test_results: null,
};

export const testJob: ExecutionJob = {
  ...runJob,
  id: "job-test-1",
  mode: "test",
  status: "completed",
  stdout: "",
  test_results: {
    total: 3,
    passed: 2,
    failed: 1,
    skipped: 0,
    duration_ms: 120,
    tests: [
      { name: "test_create_task", status: "passed", message: null, duration_ms: 5 },
      { name: "test_filter_tasks", status: "failed", message: "AssertionError: expected 1 task, got 2", duration_ms: 7 },
      { name: "test_delete_task", status: "passed", message: null, duration_ms: 4 },
    ],
  },
};

export const completedSubmission: Submission = {
  id: "sub-1",
  workspace_id: "ws-task-1",
  task_id: "task-1",
  status: "completed",
  passed: 10,
  total: 10,
  created_at: "2026-12-05T00:00:00Z",
  test_results: {
    total: 10,
    passed: 10,
    failed: 0,
    skipped: 0,
    duration_ms: 200,
    tests: [],
  },
};
