from pydantic import BaseModel, Field


class FileObj(BaseModel):
    path: str
    content: str = ""
    is_directory: bool = False
    updated_at: str | None = None


class TaskSummary(BaseModel):
    id: str
    slug: str
    title: str
    difficulty: str
    language: str
    description: str
    requirements: list[str]
    acceptance_criteria: list[str]
    test_count: int
    workspace_id: int
    completion_status: str


class TaskDetail(TaskSummary):
    instructions: str
    starter_files: list[str]


class TestInfo(BaseModel):
    name: str
    description: str


class SaveFileRequest(BaseModel):
    path: str
    content: str = ""


class CreateFileRequest(BaseModel):
    path: str
    content: str = ""
    is_directory: bool = False


class RenameFileRequest(BaseModel):
    path: str
    new_path: str


class RunRequest(BaseModel):
    workspace_id: int
    entrypoint: str | None = None


class TestRequest(BaseModel):
    workspace_id: int


class SubmissionRequest(BaseModel):
    workspace_id: int


class TestCaseResult(BaseModel):
    name: str
    status: str
    message: str = ""
    duration_ms: int = 0


class TestResults(BaseModel):
    total: int
    passed: int
    failed: int
    skipped: int
    duration_ms: int
    tests: list[TestCaseResult] = Field(default_factory=list)


class JobObj(BaseModel):
    id: int
    workspace_id: int
    task_id: str
    mode: str
    status: str
    stdout: str
    stderr: str
    exit_code: int | None
    duration_ms: int
    created_at: str
    test_results: TestResults | None = None


class SubmissionObj(BaseModel):
    id: int
    workspace_id: int
    task_id: str
    status: str
    passed: int
    total: int
    created_at: str
    test_results: TestResults
