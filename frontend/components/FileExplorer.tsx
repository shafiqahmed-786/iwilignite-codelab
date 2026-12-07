"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  Braces,
  ChevronDown,
  ChevronRight,
  File,
  FileCode2,
  FileJson2,
  FilePlus2,
  FileText,
  Folder,
  FolderOpen,
  FolderPlus,
  Pencil,
  RotateCcw,
  Trash2,
} from "lucide-react";
import { useStore } from "@/lib/store";
import { buildTree, cx, extensionOf, type TreeNode } from "@/lib/utils";
import ConfirmDialog, { type ConfirmRequest } from "./ConfirmDialog";

export function FileIcon({ path, isDirectory, expanded }: { path: string; isDirectory?: boolean; expanded?: boolean }) {
  if (isDirectory)
    return expanded ? (
      <FolderOpen size={16} className="shrink-0 text-[#dcb67a]" />
    ) : (
      <Folder size={16} className="shrink-0 text-[#dcb67a]" />
    );
  const ext = extensionOf(path);
  switch (ext) {
    case "py":
      return <FileCode2 size={16} className="shrink-0 text-[#4b8bbe]" />;
    case "js":
    case "jsx":
    case "mjs":
      return <FileCode2 size={16} className="shrink-0 text-[#e8d44d]" />;
    case "ts":
    case "tsx":
      return <FileCode2 size={16} className="shrink-0 text-[#3178c6]" />;
    case "json":
      return <FileJson2 size={16} className="shrink-0 text-[#cbcb41]" />;
    case "md":
    case "markdown":
      return <FileText size={16} className="shrink-0 text-[#519aba]" />;
    case "html":
    case "htm":
      return <FileCode2 size={16} className="shrink-0 text-[#e34c26]" />;
    case "css":
      return <Braces size={16} className="shrink-0 text-[#42a5f5]" />;
    case "yaml":
    case "yml":
      return <FileText size={16} className="shrink-0 text-[#cb171e]" />;
    case "txt":
      return <FileText size={16} className="shrink-0 text-ide-muted" />;
    default:
      return <File size={16} className="shrink-0 text-ide-muted" />;
  }
}

interface MenuState {
  x: number;
  y: number;
  path: string;
  isDirectory: boolean;
}

export default function FileExplorer() {
  const files = useStore((s) => s.files);
  const activePath = useStore((s) => s.activePath);
  const dirty = useStore((s) => s.dirty);
  const task = useStore((s) => s.currentTask);
  const openFile = useStore((s) => s.openFile);
  const createEntry = useStore((s) => s.createEntry);
  const renameEntry = useStore((s) => s.renameEntry);
  const deleteEntry = useStore((s) => s.deleteEntry);
  const resetWorkspace = useStore((s) => s.resetWorkspace);
  const toast = useStore((s) => s.toast);

  const tree = useMemo(() => buildTree(files), [files]);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [creating, setCreating] = useState<{ parent: string; isDirectory: boolean } | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [menu, setMenu] = useState<MenuState | null>(null);
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (creating || renaming) inputRef.current?.focus();
    if (renaming) inputRef.current?.select();
  }, [creating, renaming]);

  useEffect(() => {
    if (!menu) return;
    const close = () => setMenu(null);
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setMenu(null);
    window.addEventListener("click", close);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("click", close);
      window.removeEventListener("keydown", onKey);
    };
  }, [menu]);

  const toggleDir = (path: string) =>
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });

  const startCreate = (parent: string, isDirectory: boolean) => {
    setCreating({ parent, isDirectory });
    setRenaming(null);
    setDraft("");
    if (parent) setCollapsed((prev) => { const n = new Set(prev); n.delete(parent); return n; });
  };

  const validateName = (name: string): string | null => {
    const clean = name.trim().replace(/^\/+|\/+$/g, "");
    if (!clean) return "Name cannot be empty.";
    if (clean.split("/").some((p) => p === ".." || p === "." || !p))
      return "Path must not contain '.' or '..' segments.";
    if (/[\\:*?"<>|]/.test(clean)) return "Name contains invalid characters.";
    return null;
  };

  const submitCreate = async () => {
    if (!creating) return;
    const error = validateName(draft);
    if (error) {
      toast("error", error);
      return;
    }
    const clean = draft.trim().replace(/^\/+|\/+$/g, "");
    const path = creating.parent ? `${creating.parent}/${clean}` : clean;
    if (await createEntry(path, creating.isDirectory)) setCreating(null);
  };

  const submitRename = async (path: string) => {
    const error = validateName(draft);
    if (error) {
      toast("error", error);
      return;
    }
    const clean = draft.trim().replace(/^\/+|\/+$/g, "");
    const parent = path.includes("/") ? path.slice(0, path.lastIndexOf("/")) : "";
    const newPath = clean.includes("/") ? clean : parent ? `${parent}/${clean}` : clean;
    if (newPath === path) {
      setRenaming(null);
      return;
    }
    if (await renameEntry(path, newPath)) setRenaming(null);
  };

  const askDelete = (path: string, isDirectory: boolean) =>
    setConfirm({
      title: `Delete ${isDirectory ? "folder" : "file"}?`,
      message: isDirectory
        ? `"${path}" and everything inside it will be permanently deleted from this workspace.`
        : `"${path}" will be permanently deleted from this workspace.`,
      confirmLabel: "Delete",
      danger: true,
      onConfirm: () => void deleteEntry(path),
    });

  const askReset = () =>
    setConfirm({
      title: "Reset workspace?",
      message:
        "All files in this workspace will be restored to the original starter code. Your changes and any files you created will be lost.",
      confirmLabel: "Reset workspace",
      danger: true,
      onConfirm: () => void resetWorkspace(),
    });

  const inlineInput = (onSubmit: () => void, placeholder: string) => (
    <input
      ref={inputRef}
      value={draft}
      onChange={(e) => setDraft(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === "Enter") void onSubmit();
        if (e.key === "Escape") {
          setCreating(null);
          setRenaming(null);
        }
      }}
      onBlur={() => {
        setCreating(null);
        setRenaming(null);
      }}
      placeholder={placeholder}
      aria-label={placeholder}
      className="w-full min-w-0 rounded border border-ide-link bg-ide-editor px-1.5 py-0.5 text-[13px] text-ide-heading outline-none"
    />
  );

  const renderNode = (node: TreeNode, depth: number): React.ReactNode => {
    const expanded = !collapsed.has(node.path);
    const isActive = !node.isDirectory && node.path === activePath;
    const isDirty =
      node.path in dirty ||
      (node.isDirectory && Object.keys(dirty).some((p) => p.startsWith(`${node.path}/`)));

    return (
      <div key={node.path}>
        <div
          role="treeitem"
          aria-expanded={node.isDirectory ? expanded : undefined}
          aria-selected={isActive}
          tabIndex={0}
          title={node.path}
          onClick={() => {
            if (node.isDirectory) toggleDir(node.path);
            else openFile(node.path);
          }}
          onKeyDown={(e) => {
            if (e.key !== "Enter") return;
            if (node.isDirectory) toggleDir(node.path);
            else openFile(node.path);
          }}
          onContextMenu={(e) => {
            e.preventDefault();
            setMenu({ x: e.clientX, y: e.clientY, path: node.path, isDirectory: node.isDirectory });
          }}
          className={cx(
            "group flex cursor-pointer items-center gap-1 rounded-sm py-[3px] pr-1 text-[13px]",
            isActive ? "bg-ide-selected font-medium text-ide-heading" : "text-ide-text hover:bg-ide-hover",
          )}
          style={{ paddingLeft: `${8 + depth * 14}px` }}
        >
          {node.isDirectory ? (
            expanded ? <ChevronDown size={14} className="shrink-0 text-ide-muted" /> : <ChevronRight size={14} className="shrink-0 text-ide-muted" />
          ) : (
            <span className="w-[14px] shrink-0" />
          )}
          <FileIcon path={node.path} isDirectory={node.isDirectory} expanded={expanded} />
          {renaming === node.path ? (
            <span className="min-w-0 flex-1" onClick={(e) => e.stopPropagation()}>
              {inlineInput(() => submitRename(node.path), "New name")}
            </span>
          ) : (
            <span className="min-w-0 flex-1 truncate">{node.name}</span>
          )}
          {isDirty && renaming !== node.path && (
            <span className="h-2 w-2 shrink-0 rounded-full bg-ide-dot" title="Unsaved changes" aria-label="Unsaved changes" />
          )}
          <span className="hidden shrink-0 items-center group-hover:flex" onClick={(e) => e.stopPropagation()}>
            {node.isDirectory && (
              <>
                <button title="New file" aria-label={`New file in ${node.path}`} className="rounded p-0.5 text-ide-muted hover:bg-ide-hover hover:text-ide-heading" onClick={() => startCreate(node.path, false)}>
                  <FilePlus2 size={14} />
                </button>
                <button title="New folder" aria-label={`New folder in ${node.path}`} className="rounded p-0.5 text-ide-muted hover:bg-ide-hover hover:text-ide-heading" onClick={() => startCreate(node.path, true)}>
                  <FolderPlus size={14} />
                </button>
              </>
            )}
            <button
              title="Rename"
              aria-label={`Rename ${node.path}`}
              className="rounded p-0.5 text-ide-muted hover:bg-ide-hover hover:text-ide-heading"
              onClick={() => {
                setRenaming(node.path);
                setCreating(null);
                setDraft(node.name);
              }}
            >
              <Pencil size={13} />
            </button>
            <button
              title="Delete"
              aria-label={`Delete ${node.path}`}
              className="rounded p-0.5 text-ide-muted hover:bg-ide-hover hover:text-ide-error"
              onClick={() => askDelete(node.path, node.isDirectory)}
            >
              <Trash2 size={13} />
            </button>
          </span>
        </div>
        {node.isDirectory && expanded && (
          <div role="group">
            {creating?.parent === node.path && (
              <div className="flex items-center gap-1 py-[3px] pr-2" style={{ paddingLeft: `${22 + (depth + 1) * 14}px` }}>
                <FileIcon path={draft || "new"} isDirectory={creating.isDirectory} />
                {inlineInput(submitCreate, creating.isDirectory ? "Folder name" : "File name (e.g. helper.py)")}
              </div>
            )}
            {node.children.map((child) => renderNode(child, depth + 1))}
            {node.children.length === 0 && creating?.parent !== node.path && (
              <div className="py-0.5 text-2xs italic text-ide-faint" style={{ paddingLeft: `${22 + (depth + 1) * 14}px` }}>
                empty folder
              </div>
            )}
          </div>
        )}
      </div>
    );
  };

  const menuItem =
    "flex w-full items-center gap-2 px-3 py-1.5 text-left text-[13px] text-ide-text hover:bg-ide-accent hover:text-white";

  return (
    <div className="flex h-full flex-col" onContextMenu={(e) => {
      if (e.target === e.currentTarget) {
        e.preventDefault();
        setMenu({ x: e.clientX, y: e.clientY, path: "", isDirectory: true });
      }
    }}>
      <div className="flex items-center justify-between px-4 pb-1 pt-3">
        <h2 className="text-2xs font-semibold uppercase tracking-wider text-ide-muted">Explorer</h2>
        <div className="flex items-center gap-0.5">
          <button title="New file" aria-label="New file" className="rounded p-1 text-ide-muted hover:bg-ide-hover hover:text-ide-heading" onClick={() => startCreate("", false)}>
            <FilePlus2 size={15} />
          </button>
          <button title="New folder" aria-label="New folder" className="rounded p-1 text-ide-muted hover:bg-ide-hover hover:text-ide-heading" onClick={() => startCreate("", true)}>
            <FolderPlus size={15} />
          </button>
          <button title="Reset workspace to starter code" aria-label="Reset workspace" className="rounded p-1 text-ide-muted hover:bg-ide-hover hover:text-ide-heading" onClick={askReset}>
            <RotateCcw size={14} />
          </button>
        </div>
      </div>
      <div className="truncate px-4 pb-2 text-[12px] font-medium text-ide-text" title={task?.title}>
        {task ? task.slug.toUpperCase() : "WORKSPACE"}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-1 pb-3" role="tree" aria-label="Workspace files">
        {creating?.parent === "" && (
          <div className="flex items-center gap-1 py-[3px] pl-2 pr-2">
            <FileIcon path={draft || "new"} isDirectory={creating.isDirectory} />
            {inlineInput(submitCreate, creating.isDirectory ? "Folder name" : "File name (e.g. helper.py)")}
          </div>
        )}
        {tree.length === 0 && !creating ? (
          <div className="px-3 py-6 text-center text-[13px] text-ide-muted">
            <p>No files in this workspace.</p>
            <button className="mt-2 text-ide-link hover:underline" onClick={() => startCreate("", false)}>
              Create a file
            </button>
          </div>
        ) : (
          tree.map((node) => renderNode(node, 0))
        )}
      </div>

      {menu && (
        <div
          className="fixed z-[70] w-52 rounded border border-ide-border bg-ide-surface py-1 shadow-2xl"
          style={{ left: Math.min(menu.x, window.innerWidth - 220), top: Math.min(menu.y, window.innerHeight - 220) }}
          role="menu"
          onClick={(e) => e.stopPropagation()}
        >
          {menu.path && !menu.isDirectory && (
            <button className={menuItem} onClick={() => { openFile(menu.path); setMenu(null); }}>Open</button>
          )}
          <button className={menuItem} onClick={() => { startCreate(menu.isDirectory ? menu.path : menu.path.includes("/") ? menu.path.slice(0, menu.path.lastIndexOf("/")) : "", false); setMenu(null); }}>
            <FilePlus2 size={14} /> New File
          </button>
          <button className={menuItem} onClick={() => { startCreate(menu.isDirectory ? menu.path : menu.path.includes("/") ? menu.path.slice(0, menu.path.lastIndexOf("/")) : "", true); setMenu(null); }}>
            <FolderPlus size={14} /> New Folder
          </button>
          {menu.path && (
            <>
              <div className="my-1 border-t border-ide-border" />
              <button className={menuItem} onClick={() => { setRenaming(menu.path); setDraft(menu.path.split("/").pop() || menu.path); setMenu(null); }}>
                <Pencil size={14} /> Rename
              </button>
              <button className={cx(menuItem, "hover:bg-red-600")} onClick={() => { askDelete(menu.path, menu.isDirectory); setMenu(null); }}>
                <Trash2 size={14} /> Delete
              </button>
            </>
          )}
        </div>
      )}

      <ConfirmDialog request={confirm} onClose={() => setConfirm(null)} />
    </div>
  );
}
