import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ide: {
          bg: "rgb(var(--ide-bg) / <alpha-value>)",
          editor: "rgb(var(--ide-editor) / <alpha-value>)",
          sidebar: "rgb(var(--ide-sidebar) / <alpha-value>)",
          activity: "rgb(var(--ide-activity) / <alpha-value>)",
          panel: "rgb(var(--ide-panel) / <alpha-value>)",
          surface: "rgb(var(--ide-surface) / <alpha-value>)",
          elevated: "rgb(var(--ide-elevated) / <alpha-value>)",
          code: "rgb(var(--ide-code) / <alpha-value>)",
          tab: "rgb(var(--ide-tab) / <alpha-value>)",
          tabActive: "rgb(var(--ide-tab-active) / <alpha-value>)",
          hover: "rgb(var(--ide-hover) / <alpha-value>)",
          selected: "rgb(var(--ide-selected) / <alpha-value>)",
          border: "rgb(var(--ide-border) / <alpha-value>)",
          heading: "rgb(var(--ide-heading) / <alpha-value>)",
          text: "rgb(var(--ide-text) / <alpha-value>)",
          muted: "rgb(var(--ide-muted) / <alpha-value>)",
          faint: "rgb(var(--ide-faint) / <alpha-value>)",
          accent: "rgb(var(--ide-accent) / <alpha-value>)",
          accentHover: "rgb(var(--ide-accent-hover) / <alpha-value>)",
          link: "rgb(var(--ide-link) / <alpha-value>)",
          statusbar: "rgb(var(--ide-statusbar) / <alpha-value>)",
          success: "rgb(var(--ide-success) / <alpha-value>)",
          error: "rgb(var(--ide-error) / <alpha-value>)",
          warning: "rgb(var(--ide-warning) / <alpha-value>)",
          dot: "rgb(var(--ide-dot) / <alpha-value>)",
          codeInline: "rgb(var(--ide-code-inline) / <alpha-value>)",
        },
      },
      fontFamily: {
        sans: [
          "Inter",
          "-apple-system",
          "BlinkMacSystemFont",
          "Segoe UI",
          "Roboto",
          "sans-serif",
        ],
        mono: [
          "JetBrains Mono",
          "Cascadia Code",
          "Fira Code",
          "Consolas",
          "Monaco",
          "monospace",
        ],
      },
    },
  },
  plugins: [],
};

export default config;
