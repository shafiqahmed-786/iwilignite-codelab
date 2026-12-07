"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { useStore } from "@/lib/store";

export type AppTheme = "light" | "dark";

export const THEME_STORAGE_KEY = "codelab-theme";

interface ThemeContextValue {
  theme: AppTheme;
  mounted: boolean;
  setTheme: (theme: AppTheme) => void;
  toggleTheme: () => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

export function readStoredTheme(): AppTheme {
  if (typeof window === "undefined") return "light";
  try {
    const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === "dark" || saved === "light") return saved;
  } catch {
    // Ignore storage read restrictions.
  }
  return "light";
}

export function applyDocumentTheme(theme: AppTheme): void {
  if (typeof document === "undefined") return;
  document.documentElement.dataset.theme = theme;
  document.documentElement.style.colorScheme = theme;
}

function syncEditorTheme(theme: AppTheme): void {
  const store = useStore.getState();
  const targetEditorTheme = theme === "dark" ? "vs-dark" : "light";
  if (store.settings.theme !== targetEditorTheme && store.settings.theme !== "hc-black") {
    store.setSettings({ theme: targetEditorTheme });
  }
}

export default function ThemeProvider({ children }: { children: React.ReactNode }) {
  const [theme, setThemeState] = useState<AppTheme>("light");
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    const initial = readStoredTheme();
    setThemeState(initial);
    applyDocumentTheme(initial);
    syncEditorTheme(initial);
    setMounted(true);

    const onStorage = (event: StorageEvent) => {
      if (event.key !== THEME_STORAGE_KEY) return;
      const next: AppTheme = event.newValue === "dark" ? "dark" : "light";
      setThemeState(next);
      applyDocumentTheme(next);
      syncEditorTheme(next);
    };
    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, []);

  const setTheme = useCallback((next: AppTheme) => {
    setThemeState(next);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, next);
    } catch {
      // Ignore storage write restrictions.
    }
    applyDocumentTheme(next);
    const targetEditorTheme = next === "dark" ? "vs-dark" : "light";
    useStore.getState().setSettings({ theme: targetEditorTheme });
  }, []);

  const toggleTheme = useCallback(() => {
    setTheme(theme === "dark" ? "light" : "dark");
  }, [theme, setTheme]);

  const value = useMemo(
    () => ({ theme, mounted, setTheme, toggleTheme }),
    [theme, mounted, setTheme, toggleTheme],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    // Graceful fallback if a component test renders outside ThemeProvider.
    return {
      theme: readStoredTheme(),
      mounted: true,
      setTheme: (next: AppTheme) => {
        try {
          window.localStorage.setItem(THEME_STORAGE_KEY, next);
        } catch {
          // Ignore storage restrictions.
        }
        applyDocumentTheme(next);
        useStore.getState().setSettings({ theme: next === "dark" ? "vs-dark" : "light" });
      },
      toggleTheme: () => {
        const current = readStoredTheme();
        const next: AppTheme = current === "dark" ? "light" : "dark";
        try {
          window.localStorage.setItem(THEME_STORAGE_KEY, next);
        } catch {
          // Ignore storage restrictions.
        }
        applyDocumentTheme(next);
        useStore.getState().setSettings({ theme: next === "dark" ? "vs-dark" : "light" });
      },
    };
  }
  return ctx;
}
