import { describe, expect, it } from "vitest";
import {
  buildTree,
  formatDuration,
  languageForPath,
  parseProblems,
  pickEntrypoint,
} from "@/lib/utils";
import type { WorkspaceFile } from "@/lib/types";

const f = (path: string, is_directory = false): WorkspaceFile => ({
  path,
  content: "",
  is_directory,
  updated_at: null,
});

describe("buildTree", () => {
  it("builds nested folders, materialises implicit dirs and sorts folders first", () => {
    const tree = buildTree([
      f("main.py"),
      f("app/models.py"),
      f("app/routes/notes.py"),
      f("README.md"),
      f("empty", true),
    ]);
    expect(tree.map((n) => n.name)).toEqual(["app", "empty", "main.py", "README.md"]);
    const app = tree[0];
    expect(app.isDirectory).toBe(true);
    expect(app.children.map((n) => n.name)).toEqual(["routes", "models.py"]);
    expect(app.children[0].children[0].path).toBe("app/routes/notes.py");
    expect(tree[1].children).toEqual([]);
  });

  it("returns an empty tree for no files", () => {
    expect(buildTree([])).toEqual([]);
  });
});

describe("languageForPath", () => {
  it("detects supported languages by extension", () => {
    expect(languageForPath("main.py")).toBe("python");
    expect(languageForPath("src/app.tsx")).toBe("typescript");
    expect(languageForPath("index.js")).toBe("javascript");
    expect(languageForPath("data.json")).toBe("json");
    expect(languageForPath("README.md")).toBe("markdown");
    expect(languageForPath("index.html")).toBe("html");
    expect(languageForPath("styles.css")).toBe("css");
    expect(languageForPath("config.yaml")).toBe("yaml");
    expect(languageForPath("notes.txt")).toBe("plaintext");
    expect(languageForPath("Dockerfile")).toBe("dockerfile");
    expect(languageForPath("mystery.xyz")).toBe("plaintext");
  });
});

describe("pickEntrypoint", () => {
  const files = [f("helper.py"), f("main.py"), f("README.md")];
  it("prefers the active Python file", () => {
    expect(pickEntrypoint(files, "helper.py")).toBe("helper.py");
  });
  it("falls back to main.py when the active file is not Python", () => {
    expect(pickEntrypoint(files, "README.md")).toBe("main.py");
  });
  it("falls back to the first Python file, or null when there is none", () => {
    expect(pickEntrypoint([f("a.py")], null)).toBe("a.py");
    expect(pickEntrypoint([f("README.md")], null)).toBeNull();
  });
});

describe("parseProblems", () => {
  it("extracts file, line and message from a Python traceback", () => {
    const stderr = [
      "Traceback (most recent call last):",
      '  File "main.py", line 3, in <module>',
      "    run()",
      '  File "task_service.py", line 42, in create',
      "ValueError: duplicate id",
    ].join("\n");
    expect(parseProblems(stderr)).toEqual([
      { file: "task_service.py", line: 42, message: "ValueError: duplicate id" },
    ]);
  });
  it("returns nothing for empty stderr", () => {
    expect(parseProblems("")).toEqual([]);
    expect(parseProblems("   \n")).toEqual([]);
  });
});

describe("formatDuration", () => {
  it("formats milliseconds and seconds", () => {
    expect(formatDuration(42)).toBe("42 ms");
    expect(formatDuration(1500)).toBe("1.50 s");
    expect(formatDuration(null)).toBe("—");
  });
});
