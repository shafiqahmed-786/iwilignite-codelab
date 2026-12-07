import type { Metadata } from "next";
import "./globals.css";
import AuthProvider from "@/components/AuthProvider";
import ThemeProvider from "@/components/ThemeProvider";

export const metadata: Metadata = {
  title: "iWilignite CodeLab — SDE Coding Sandbox",
  description:
    "Browser-based interactive coding sandbox for SDE assessment tasks: edit, run, test and submit Python projects in a VS Code-inspired IDE.",
};

const THEME_INIT_SCRIPT = `(function(){try{var t=localStorage.getItem("codelab-theme");var resolved=t==="dark"?"dark":"light";document.documentElement.dataset.theme=resolved;document.documentElement.style.colorScheme=resolved;}catch(e){document.documentElement.dataset.theme="light";document.documentElement.style.colorScheme="light";}})();`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-theme="light" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      <body>
        <ThemeProvider>
          <AuthProvider>{children}</AuthProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
