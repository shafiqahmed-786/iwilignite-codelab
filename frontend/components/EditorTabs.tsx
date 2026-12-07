"use client";
import { X } from "lucide-react";
import { useStore } from "@/lib/store";
import { cx } from "@/lib/utils";
import { FileIcon } from "./FileExplorer";

export default function EditorTabs() {
  const openTabs = useStore((s) => s.openTabs);
  const activePath = useStore((s) => s.activePath);
  const dirty = useStore((s) => s.dirty);
  const setActive = useStore((s) => s.setActive);
  const closeTab = useStore((s) => s.closeTab);

  if (openTabs.length === 0)
    return <div className="h-9 shrink-0 border-b border-ide-border bg-ide-activity" />;

  return (
    <div className="flex h-9 shrink-0 items-stretch overflow-x-auto border-b border-ide-border bg-ide-activity" role="tablist" aria-label="Open files">
      {openTabs.map((path) => {
        const active = path === activePath;
        const isDirty = path in dirty;
        const name = path.split("/").pop() || path;
        return (
          <div
            key={path}
            role="tab"
            aria-selected={active}
            title={path}
            onClick={() => setActive(path)}
            onAuxClick={(e) => {
              if (e.button === 1) closeTab(path);
            }}
            className={cx(
              "group flex shrink-0 cursor-pointer items-center gap-1.5 border-r border-ide-border px-3 text-[13px]",
              active
                ? "bg-ide-tabActive text-ide-heading shadow-[inset_0_2px_0_rgb(var(--ide-link))]"
                : "bg-ide-tab text-ide-muted hover:text-ide-heading",
            )}
          >
            <FileIcon path={path} />
            <span>{name}</span>
            <button
              aria-label={`Close ${name}`}
              title={isDirty ? "Close (unsaved changes are kept in the workspace)" : "Close"}
              onClick={(e) => {
                e.stopPropagation();
                closeTab(path);
              }}
              className="ml-1 flex h-4 w-4 items-center justify-center rounded text-ide-muted hover:bg-ide-hover hover:text-ide-heading"
            >
              {isDirty ? (
                <span className="h-2 w-2 rounded-full bg-ide-dot group-hover:hidden" aria-label="Unsaved" />
              ) : null}
              <X size={13} className={isDirty ? "hidden group-hover:block" : ""} />
            </button>
          </div>
        );
      })}
    </div>
  );
}
