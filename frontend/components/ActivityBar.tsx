"use client";
import { BookOpen, Files, ListChecks, Settings } from "lucide-react";
import { useStore, type SidePanel } from "@/lib/store";
import { cx } from "@/lib/utils";

export default function ActivityBar() {
  const sidePanel = useStore((s) => s.sidePanel);
  const sidePanelOpen = useStore((s) => s.sidePanelOpen);
  const instructionsOpen = useStore((s) => s.instructionsOpen);
  const setSidePanel = useStore((s) => s.setSidePanel);
  const setInstructionsOpen = useStore((s) => s.setInstructionsOpen);
  const tasks = useStore((s) => s.tasks);
  const completed = tasks.filter((t) => t.completion_status === "completed").length;

  const item = (panel: SidePanel, label: string, Icon: typeof Files, badge?: string) => (
    <button
      key={panel}
      onClick={() => setSidePanel(panel)}
      title={label}
      aria-label={label}
      aria-pressed={sidePanelOpen && sidePanel === panel}
      className={cx(
        "relative flex h-12 w-12 items-center justify-center border-l-2 text-ide-muted transition-colors hover:text-ide-heading",
        sidePanelOpen && sidePanel === panel
          ? "border-ide-link text-ide-heading"
          : "border-transparent",
      )}
    >
      <Icon size={24} strokeWidth={1.5} />
      {badge && (
        <span className="absolute bottom-1.5 right-1.5 rounded-full bg-ide-accent px-1 text-[9px] font-semibold leading-3.5 text-white">
          {badge}
        </span>
      )}
    </button>
  );

  return (
    <nav className="flex w-12 shrink-0 flex-col items-center border-r border-ide-border bg-ide-activity py-1" aria-label="Activity bar">
      {item("explorer", "Explorer", Files)}
      {item("tasks", "Tasks", ListChecks, tasks.length ? `${completed}/${tasks.length}` : undefined)}
      <button
        onClick={() => setInstructionsOpen(!instructionsOpen)}
        title="Task instructions"
        aria-label="Task instructions"
        aria-pressed={instructionsOpen}
        className={cx(
          "flex h-12 w-12 items-center justify-center border-l-2 text-ide-muted transition-colors hover:text-ide-heading",
          instructionsOpen ? "border-ide-link text-ide-heading" : "border-transparent",
        )}
      >
        <BookOpen size={24} strokeWidth={1.5} />
      </button>
      <div className="flex-1" />
      {item("settings", "Settings", Settings)}
    </nav>
  );
}
