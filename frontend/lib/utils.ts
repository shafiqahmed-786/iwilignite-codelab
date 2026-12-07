import type { WorkspaceFile } from "./types";

export function cx(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

const LANGUAGE_BY_EXT: Record<string, string> = {
  py: "python",
  js: "javascript",
  jsx: "javascript",
  mjs: "javascript",
  ts: "typescript",
  tsx: "typescript",
  json: "json",
  md: "markdown",
  markdown: "markdown",
  html: "html",
  htm: "html",
  css: "css",
  yaml: "yaml",
  yml: "yaml",
  txt: "plaintext",
  toml: "ini",
  sh: "shell",
  sql: "sql",
};

export function languageForPath(path: string): string {
  const name = path.split("/").pop() || path;
  if (name === "Dockerfile") return "dockerfile";
  const ext = name.includes(".") ? name.split(".").pop()!.toLowerCase() : "";
  return LANGUAGE_BY_EXT[ext] || "plaintext";
}

export function extensionOf(path: string): string {
  const name = path.split("/").pop() || "";
  return name.includes(".") ? name.split(".").pop()!.toLowerCase() : "";
}

export interface TreeNode {
  name: string;
  path: string;
  isDirectory: boolean;
  children: TreeNode[];
}

/** Build a nested tree from the flat workspace file list. Folders that only
 *  exist implicitly (as a path prefix) are materialised as nodes. */
export function buildTree(files: WorkspaceFile[]): TreeNode[] {
  const root: TreeNode = { name: "", path: "", isDirectory: true, children: [] };
  const byPath = new Map<string, TreeNode>([["", root]]);

  const ensureDir = (dirPath: string): TreeNode => {
    const existing = byPath.get(dirPath);
    if (existing) return existing;
    const parentPath = dirPath.includes("/")
      ? dirPath.slice(0, dirPath.lastIndexOf("/"))
      : "";
    const parent = ensureDir(parentPath);
    const node: TreeNode = {
      name: dirPath.split("/").pop() || dirPath,
      path: dirPath,
      isDirectory: true,
      children: [],
    };
    parent.children.push(node);
    byPath.set(dirPath, node);
    return node;
  };

  const sorted = [...files].sort((a, b) => a.path.localeCompare(b.path));
  for (const file of sorted) {
    const clean = file.path.replace(/^\/+/, "");
    if (!clean) continue;
    if (file.is_directory) {
      ensureDir(clean);
      continue;
    }
    const parentPath = clean.includes("/")
      ? clean.slice(0, clean.lastIndexOf("/"))
      : "";
    const parent = ensureDir(parentPath);
    parent.children.push({
      name: clean.split("/").pop() || clean,
      path: clean,
      isDirectory: false,
      children: [],
    });
  }

  const sortNodes = (nodes: TreeNode[]) => {
    nodes.sort((a, b) =>
      a.isDirectory === b.isDirectory
        ? a.name.localeCompare(b.name)
        : a.isDirectory
          ? -1
          : 1,
    );
    nodes.forEach((n) => sortNodes(n.children));
  };
  sortNodes(root.children);
  return root.children;
}

/** Pick the entrypoint for "Run Code": active .py file, else main.py,
 *  else the first Python file in the workspace. */
export function pickEntrypoint(
  files: WorkspaceFile[],
  activePath: string | null,
): string | null {
  const pyFiles = files.filter((f) => !f.is_directory && f.path.endsWith(".py"));
  if (activePath && activePath.endsWith(".py")) return activePath;
  const main = pyFiles.find((f) => f.path === "main.py" || f.path.endsWith("/main.py"));
  if (main) return main.path;
  return pyFiles[0]?.path ?? null;
}

export interface ParsedProblem {
  file: string | null;
  line: number | null;
  message: string;
}

/** Extract `File "x.py", line N` style locations from a Python traceback. */
export function parseProblems(stderr: string): ParsedProblem[] {
  if (!stderr.trim()) return [];
  const problems: ParsedProblem[] = [];
  const lines = stderr.split("\n");
  const fileRe = /File "([^"]+)", line (\d+)/;
  let lastLocation: { file: string; line: number } | null = null;
  for (const line of lines) {
    const m = line.match(fileRe);
    if (m) lastLocation = { file: m[1], line: parseInt(m[2], 10) };
  }
  const errorLine = [...lines].reverse().find((l) => /^\w*(Error|Exception|Warning):/.test(l.trim()));
  if (lastLocation || errorLine) {
    problems.push({
      file: lastLocation?.file ?? null,
      line: lastLocation?.line ?? null,
      message: (errorLine || lines.filter(Boolean).pop() || "Execution error").trim(),
    });
  } else if (stderr.trim()) {
    problems.push({ file: null, line: null, message: stderr.trim().split("\n")[0] });
  }
  return problems;
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms == null) return "—";
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

export function starterContentFor(path: string): string {
  if (path.endsWith(".py")) return `# ${path}\n\n`;
  if (path.endsWith(".md")) return `# ${path.split("/").pop()?.replace(/\.md$/, "")}\n\n`;
  if (path.endsWith(".json")) return "{\n}\n";
  if (path.endsWith(".html"))
    return "<!DOCTYPE html>\n<html>\n  <head><title>Page</title></head>\n  <body></body>\n</html>\n";
  return "";
}
