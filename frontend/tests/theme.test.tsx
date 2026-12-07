import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { pathnameMock, pushMock, replaceMock, setThemeSpy } = vi.hoisted(() => ({
  pathnameMock: vi.fn(() => "/settings"),
  pushMock: vi.fn(),
  replaceMock: vi.fn(),
  setThemeSpy: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: pushMock, replace: replaceMock }),
  usePathname: () => pathnameMock(),
  useSearchParams: () => new URLSearchParams(),
}));

vi.mock("@monaco-editor/react", async () => {
  const ReactMod = await import("react");
  return {
    default: function MockMonacoEditor({
      value,
      onChange,
      onMount,
      path,
      theme,
    }: {
      value: string;
      onChange: (v: string) => void;
      onMount?: (editor: unknown, monacoInstance: unknown) => void;
      path: string;
      theme: string;
    }) {
      const mountCalled = ReactMod.useRef(false);
      ReactMod.useEffect(() => {
        if (mountCalled.current) return;
        mountCalled.current = true;
        const editorMock = {
          onDidChangeCursorPosition: vi.fn(),
          addCommand: vi.fn(),
          focus: vi.fn(),
        };
        const monacoMock = {
          KeyMod: { CtrlCmd: 2048, Shift: 1024 },
          KeyCode: { KeyS: 49, Enter: 3 },
          editor: { setTheme: setThemeSpy },
        };
        onMount?.(editorMock, monacoMock);
      }, [onMount]);

      return (
        <textarea
          data-testid="monaco-editor"
          data-theme={theme}
          aria-label={`Editor for ${path}`}
          value={value}
          onChange={(e) => onChange(e.target.value)}
        />
      );
    },
    loader: { config: vi.fn() },
  };
});

vi.mock("monaco-editor", () => ({}));

import AuthProvider from "@/components/AuthProvider";
import { AuthShell } from "@/components/AuthShell";
import CodeEditor from "@/components/CodeEditor";
import SettingsPanel from "@/components/SettingsPanel";
import ThemeProvider, { THEME_STORAGE_KEY } from "@/components/ThemeProvider";
import ThemeToggle from "@/components/ThemeToggle";
import Toolbar from "@/components/Toolbar";
import SettingsPage from "@/app/settings/page";
import { useStore } from "@/lib/store";
import { setAccessToken } from "@/lib/auth";
import { detail1, files1 } from "./fixtures";

function resetIdeStore() {
  useStore.setState({
    loading: false,
    loadError: null,
    backendStatus: "online",
    workerStatus: "ok",
    currentTask: detail1,
    files: files1,
    openTabs: ["main.py", "tests/test_app.py"],
    activePath: "main.py",
    dirty: {},
    saveStatus: "saved",
    settings: {
      fontSize: 14,
      wordWrap: false,
      minimap: true,
      theme: "light",
      tabSize: 4,
    },
  });
}

describe("Theme system (Light default & Dark toggle)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    document.documentElement.removeAttribute("data-theme");
    document.documentElement.style.colorScheme = "";
    resetIdeStore();
  });

  it("uses Light Mode as the initial default when no preference is stored", () => {
    render(
      <ThemeProvider>
        <ThemeToggle />
      </ThemeProvider>,
    );

    const toggle = screen.getByTestId("theme-toggle");
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(toggle).toHaveTextContent("Light");
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    expect(toggle).toHaveAccessibleName("Switch to Dark Mode");
    expect(useStore.getState().settings.theme).toBe("light");
  });

  it("switches to Dark Mode, switches back to Light Mode, and persists across refreshes", async () => {
    const user = userEvent.setup();
    const { unmount } = render(
      <ThemeProvider>
        <ThemeToggle />
      </ThemeProvider>,
    );

    await user.click(screen.getByTestId("theme-toggle"));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
    expect(screen.getByTestId("theme-toggle")).toHaveTextContent("Dark");
    expect(screen.getByTestId("theme-toggle")).toHaveAttribute("aria-pressed", "true");

    // Simulate a page refresh by unmounting and mounting a fresh provider
    unmount();
    document.documentElement.removeAttribute("data-theme");

    render(
      <ThemeProvider>
        <ThemeToggle />
      </ThemeProvider>,
    );
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(screen.getByTestId("theme-toggle")).toHaveTextContent("Dark");

    // Switch back to Light Mode
    await user.click(screen.getByTestId("theme-toggle"));
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
    expect(screen.getByTestId("theme-toggle")).toHaveTextContent("Light");
  });

  it("keeps theme consistent across navigation between auth, IDE toolbar, and settings views", async () => {
    const user = userEvent.setup();
    const { unmount } = render(
      <ThemeProvider>
        <AuthShell title="Sign in">
          <p>Auth form</p>
        </AuthShell>
      </ThemeProvider>,
    );

    // Switch to dark mode on the login screen
    const toggles = screen.getAllByTestId("theme-toggle");
    await user.click(toggles[0]);
    expect(document.documentElement.dataset.theme).toBe("dark");
    unmount();

    // Navigate to IDE Toolbar — Dark Mode stays active
    render(
      <ThemeProvider>
        <Toolbar onSubmitRequest={() => {}} />
      </ThemeProvider>,
    );
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(screen.getByTestId("theme-toggle")).toHaveAttribute("data-theme-state", "dark");
    expect(screen.getByTestId("theme-toggle")).toHaveAttribute("aria-pressed", "true");
  });

  it("updates Monaco theme dynamically without losing active file, open tabs, or unsaved edits", async () => {
    const user = userEvent.setup();
    render(
      <ThemeProvider>
        <Toolbar onSubmitRequest={() => {}} />
        <CodeEditor />
        <SettingsPanel />
      </ThemeProvider>,
    );

    const editorBefore = screen.getByTestId("monaco-editor") as HTMLTextAreaElement;
    expect(editorBefore).toHaveAttribute("data-theme", "light");

    // Simulate candidate typing unsaved edits in main.py
    await user.type(editorBefore, "\n# unsaved candidate edit");
    const dirtyContent = useStore.getState().dirty["main.py"];
    expect(dirtyContent).toContain("# unsaved candidate edit");

    // Toggle theme via IDE toolbar button
    await user.click(screen.getByTestId("theme-toggle"));

    const editorAfterDark = screen.getByTestId("monaco-editor") as HTMLTextAreaElement;
    expect(editorAfterDark).toHaveAttribute("data-theme", "vs-dark");
    expect(setThemeSpy).toHaveBeenCalledWith("vs-dark");
    expect(useStore.getState().activePath).toBe("main.py");
    expect(useStore.getState().openTabs).toEqual(["main.py", "tests/test_app.py"]);
    expect(useStore.getState().dirty["main.py"]).toBe(dirtyContent);
    expect(editorAfterDark.value).toBe(dirtyContent);

    // Toggle back to Light via IDE SettingsPanel select
    await user.selectOptions(screen.getByLabelText("Editor theme"), "light");
    expect(screen.getByTestId("monaco-editor")).toHaveAttribute("data-theme", "light");
    expect(setThemeSpy).toHaveBeenCalledWith("light");
    expect(useStore.getState().dirty["main.py"]).toBe(dirtyContent);
  });

  it("keeps Settings Appearance section and header ThemeToggle synchronized", async () => {
    const user = userEvent.setup();
    pathnameMock.mockReturnValue("/settings");
    setAccessToken("tok-test");

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/api/auth/refresh") || url.includes("/api/auth/me")) {
        return new Response(
          JSON.stringify({
            access_token: "tok-test",
            csrf_token: "csrf-test",
            user: {
              id: "u1",
              name: "Shafiq Khan",
              email: "shafiq@example.com",
              email_verified: true,
              status: "active",
              is_super_admin: false,
            },
            memberships: [
              {
                tenant_id: "t1",
                tenant_name: "Acme Hiring",
                tenant_slug: "acme",
                role: "candidate",
                status: "active",
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/sessions")) {
        return new Response(JSON.stringify({ sessions: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify({}), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    render(
      <ThemeProvider>
        <AuthProvider>
          <SettingsPage />
        </AuthProvider>
      </ThemeProvider>,
    );

    const lightRadio = await screen.findByTestId("settings-theme-light");
    const darkRadio = screen.getByTestId("settings-theme-dark");
    const headerToggle = screen.getByTestId("theme-toggle");

    expect(lightRadio).toHaveAttribute("aria-checked", "true");
    expect(darkRadio).toHaveAttribute("aria-checked", "false");
    expect(headerToggle).toHaveTextContent("Light");
    expect(screen.getByTestId("current-theme-label")).toHaveTextContent(/light/i);

    // Select Dark Mode inside Settings Appearance section -> header toggle updates immediately
    await user.click(darkRadio);
    await waitFor(() => {
      expect(darkRadio).toHaveAttribute("aria-checked", "true");
      expect(headerToggle).toHaveTextContent("Dark");
      expect(screen.getByTestId("current-theme-label")).toHaveTextContent(/dark/i);
    });

    // Click header toggle -> Settings Appearance section updates immediately back to Light
    await user.click(headerToggle);
    await waitFor(() => {
      expect(lightRadio).toHaveAttribute("aria-checked", "true");
      expect(darkRadio).toHaveAttribute("aria-checked", "false");
      expect(headerToggle).toHaveTextContent("Light");
    });
  });
});
