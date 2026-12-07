import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import MarkdownView from "@/components/MarkdownView";

describe("MarkdownView", () => {
  it("renders headings, bold, inline code, lists and code blocks", () => {
    render(
      <MarkdownView
        markdown={[
          "# Title",
          "",
          "Fix the **filtering** bug in `task_service.py`.",
          "",
          "- first item",
          "- second item",
          "",
          "1. step one",
          "2. step two",
          "",
          "```python",
          "print('hi')",
          "```",
        ].join("\n")}
      />,
    );
    expect(screen.getByRole("heading", { name: "Title" })).toBeInTheDocument();
    expect(screen.getByText("filtering").tagName).toBe("STRONG");
    expect(screen.getByText("task_service.py").tagName).toBe("CODE");
    expect(screen.getByText("first item")).toBeInTheDocument();
    expect(screen.getByText("step two")).toBeInTheDocument();
    expect(screen.getByText("print('hi')")).toBeInTheDocument();
  });

  it("escapes raw HTML instead of injecting it", () => {
    const { container } = render(
      <MarkdownView markdown={'Hello <script>alert("x")</script> world'} />,
    );
    expect(container.querySelector("script")).toBeNull();
    expect(container.textContent).toContain('<script>alert("x")</script>');
  });
});
