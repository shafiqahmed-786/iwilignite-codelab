"use client";
import React from "react";

/**
 * Minimal, safe Markdown renderer for task instructions.
 * Supports headings, paragraphs, bold, inline code, fenced code blocks,
 * ordered/unordered lists, blockquotes and horizontal rules.
 * All text is rendered as React text nodes (never innerHTML), so raw HTML
 * in the source is escaped by construction.
 */

function renderInline(text: string, keyPrefix: string): React.ReactNode[] {
  const parts: React.ReactNode[] = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let i = 0;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) parts.push(text.slice(last, m.index));
    const token = m[0];
    if (token.startsWith("**"))
      parts.push(<strong key={`${keyPrefix}-${i++}`} className="font-semibold text-ide-heading">{token.slice(2, -2)}</strong>);
    else if (token.startsWith("`"))
      parts.push(
        <code key={`${keyPrefix}-${i++}`} className="rounded bg-ide-elevated px-1 py-0.5 font-mono text-[12px] text-ide-codeInline">
          {token.slice(1, -1)}
        </code>,
      );
    else parts.push(<em key={`${keyPrefix}-${i++}`}>{token.slice(1, -1)}</em>);
    last = m.index + token.length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

export default function MarkdownView({ markdown }: { markdown: string }) {
  const blocks: React.ReactNode[] = [];
  const lines = (markdown || "").replace(/\r\n/g, "\n").split("\n");
  let i = 0;
  let key = 0;

  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i++;
      continue;
    }
    if (line.startsWith("```")) {
      const code: string[] = [];
      i++;
      while (i < lines.length && !lines[i].startsWith("```")) code.push(lines[i++]);
      i++;
      blocks.push(
        <pre key={key++} className="my-2 overflow-x-auto rounded border border-ide-border bg-ide-code p-3 font-mono text-[12px] leading-relaxed text-ide-text">
          {code.join("\n")}
        </pre>,
      );
      continue;
    }
    const heading = line.match(/^(#{1,4})\s+(.*)$/);
    if (heading) {
      const level = heading[1].length;
      const cls =
        level === 1
          ? "mt-4 mb-2 text-[17px] font-semibold text-ide-heading"
          : level === 2
            ? "mt-4 mb-1.5 text-[15px] font-semibold text-ide-heading"
            : "mt-3 mb-1 text-[13px] font-semibold uppercase tracking-wide text-ide-muted";
      const Tag = (`h${Math.min(level + 1, 6)}` as "h2" | "h3" | "h4" | "h5");
      blocks.push(<Tag key={key++} className={cls}>{renderInline(heading[2], `h${key}`)}</Tag>);
      i++;
      continue;
    }
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) {
      blocks.push(<hr key={key++} className="my-3 border-ide-border" />);
      i++;
      continue;
    }
    if (/^\s*[-*]\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*[-*]\s+/, ""));
        i++;
      }
      blocks.push(
        <ul key={key++} className="my-1.5 list-disc space-y-1 pl-5">
          {items.map((item, idx) => (
            <li key={idx}>{renderInline(item, `li${key}-${idx}`)}</li>
          ))}
        </ul>,
      );
      continue;
    }
    if (/^\s*\d+[.)]\s+/.test(line)) {
      const items: string[] = [];
      while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])) {
        items.push(lines[i].replace(/^\s*\d+[.)]\s+/, ""));
        i++;
      }
      blocks.push(
        <ol key={key++} className="my-1.5 list-decimal space-y-1 pl-5">
          {items.map((item, idx) => (
            <li key={idx}>{renderInline(item, `ol${key}-${idx}`)}</li>
          ))}
        </ol>,
      );
      continue;
    }
    if (line.startsWith("> ")) {
      blocks.push(
        <blockquote key={key++} className="my-2 border-l-2 border-ide-accent bg-ide-elevated px-3 py-1.5 text-ide-text">
          {renderInline(line.slice(2), `q${key}`)}
        </blockquote>,
      );
      i++;
      continue;
    }
    const para: string[] = [line];
    i++;
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^(#{1,4}\s|```|\s*[-*]\s|\s*\d+[.)]\s|> )/.test(lines[i])
    ) {
      para.push(lines[i]);
      i++;
    }
    blocks.push(
      <p key={key++} className="my-1.5 leading-relaxed">
        {renderInline(para.join(" "), `p${key}`)}
      </p>,
    );
  }

  return <div className="text-[13px] text-ide-text">{blocks}</div>;
}
