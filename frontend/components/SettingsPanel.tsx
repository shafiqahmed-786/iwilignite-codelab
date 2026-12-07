"use client";
import { useStore } from "@/lib/store";
import type { EditorSettings } from "@/lib/types";
import { useTheme } from "./ThemeProvider";

const SHORTCUTS: Array<[string, string]> = [
  ["Ctrl + S", "Save active file"],
  ["Ctrl + Enter", "Run code"],
  ["Ctrl + Shift + Enter", "Run tests"],
  ["Ctrl + F / Ctrl + H", "Find / replace in editor"],
  ["Ctrl + `", "Toggle bottom panel"],
];

export default function SettingsPanel() {
  const settings = useStore((s) => s.settings);
  const setSettings = useStore((s) => s.setSettings);
  const { setTheme } = useTheme();

  const row = "flex items-center justify-between gap-3 py-2";
  const label = "text-[13px] text-ide-text";
  const select =
    "rounded border border-ide-border bg-ide-surface px-2 py-1 text-[13px] text-ide-text outline-none focus:border-ide-link";

  const toggle = (key: "wordWrap" | "minimap", text: string) => (
    <div className={row}>
      <label htmlFor={`set-${key}`} className={label}>{text}</label>
      <input
        id={`set-${key}`}
        type="checkbox"
        checked={settings[key]}
        onChange={(e) => setSettings({ [key]: e.target.checked })}
        className="h-4 w-4 accent-ide-accent"
      />
    </div>
  );

  return (
    <div className="flex h-full flex-col overflow-y-auto">
      <h2 className="px-4 pb-1 pt-3 text-2xs font-semibold uppercase tracking-wider text-ide-muted">
        Settings
      </h2>
      <div className="px-4">
        <div className={row}>
          <label htmlFor="set-font" className={label}>Font size</label>
          <span className="flex items-center gap-2">
            <input
              id="set-font"
              type="range"
              min={12}
              max={20}
              value={settings.fontSize}
              onChange={(e) => setSettings({ fontSize: Number(e.target.value) })}
              className="w-24 accent-ide-accent"
            />
            <span className="w-8 text-right font-mono text-[12px] text-ide-muted">{settings.fontSize}px</span>
          </span>
        </div>
        {toggle("wordWrap", "Word wrap")}
        {toggle("minimap", "Minimap")}
        <div className={row}>
          <label htmlFor="set-theme" className={label}>Editor theme</label>
          <select
            id="set-theme"
            className={select}
            value={settings.theme}
            onChange={(e) => {
              const value = e.target.value as EditorSettings["theme"];
              if (value === "light") {
                setTheme("light");
              } else if (value === "vs-dark") {
                setTheme("dark");
              } else {
                setSettings({ theme: value });
              }
            }}
          >
            <option value="light">Light (Default)</option>
            <option value="vs-dark">Dark (VS Code)</option>
            <option value="hc-black">High contrast</option>
          </select>
        </div>
        <div className={row}>
          <label htmlFor="set-tab" className={label}>Tab size</label>
          <select
            id="set-tab"
            className={select}
            value={settings.tabSize}
            onChange={(e) => setSettings({ tabSize: Number(e.target.value) })}
          >
            {[2, 4, 8].map((n) => (
              <option key={n} value={n}>{n} spaces</option>
            ))}
          </select>
        </div>
        <p className="py-2 text-2xs leading-relaxed text-ide-faint">
          Settings are stored in your browser (localStorage) and apply immediately.
        </p>

        <h3 className="pb-1 pt-4 text-2xs font-semibold uppercase tracking-wider text-ide-muted">
          Keyboard shortcuts
        </h3>
        <ul className="space-y-1.5 pb-4">
          {SHORTCUTS.map(([keys, what]) => (
            <li key={keys} className="flex items-center justify-between gap-2 text-[12px]">
              <span className="text-ide-muted">{what}</span>
              <kbd className="rounded border border-ide-border bg-ide-elevated px-1.5 py-0.5 font-mono text-[11px] text-ide-text">
                {keys}
              </kbd>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}
