"use client";

import { Moon, Sun } from "lucide-react";
import { useTheme } from "./ThemeProvider";

interface ThemeToggleProps {
  compact?: boolean;
  className?: string;
}

export default function ThemeToggle({ compact = false, className = "" }: ThemeToggleProps) {
  const { theme, mounted, toggleTheme } = useTheme();
  const isDark = mounted && theme === "dark";
  const label = isDark ? "Switch to Light Mode" : "Switch to Dark Mode";

  return (
    <button
      type="button"
      onClick={toggleTheme}
      aria-label={label}
      aria-pressed={isDark}
      title={`${label} (Current: ${isDark ? "Dark" : "Light"})`}
      data-testid="theme-toggle"
      data-theme-state={isDark ? "dark" : "light"}
      className={`inline-flex shrink-0 items-center justify-center gap-1.5 rounded-md border border-ide-border bg-ide-surface px-2 py-1.5 text-xs font-medium text-ide-text shadow-sm transition-colors hover:bg-ide-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ide-link ${
        compact ? "h-7 px-2" : "h-8 min-w-[82px] px-2.5"
      } ${className}`}
    >
      {isDark ? (
        <Moon size={14} className="shrink-0 text-ide-link" aria-hidden="true" />
      ) : (
        <Sun size={14} className="shrink-0 text-ide-warning" aria-hidden="true" />
      )}
      {!compact && <span className="w-9 text-left">{isDark ? "Dark" : "Light"}</span>}
    </button>
  );
}
