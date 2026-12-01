"use client";

import Link from "next/link";
import type { ReactNode } from "react";

function inline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\)|\*[^*]+\*)/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let index = 0;
  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) nodes.push(text.slice(lastIndex, match.index));
    const token = match[0];
    const key = `${keyPrefix}-${index++}`;
    if (token.startsWith("**")) {
      nodes.push(<strong key={key}>{token.slice(2, -2)}</strong>);
    } else if (token.startsWith("`")) {
      nodes.push(
        <code key={key} className="rounded bg-surface-muted px-1 py-0.5 font-mono text-[0.92em] text-ink">
          {token.slice(1, -1)}
        </code>,
      );
    } else if (token.startsWith("[")) {
      const label = token.slice(1, token.indexOf("]"));
      const href = token.slice(token.indexOf("(") + 1, -1);
      const safe = /^(https?:\/\/|\/|#)/.test(href);
      nodes.push(
        safe ? (
          href.startsWith("http") ? (
            <a key={key} href={href} target="_blank" rel="noreferrer" className="text-teal underline">
              {label}
            </a>
          ) : (
            <Link key={key} href={href} className="text-teal underline">
              {label}
            </Link>
          )
        ) : (
          <span key={key}>{label}</span>
        ),
      );
    } else {
      nodes.push(<em key={key}>{token.slice(1, -1)}</em>);
    }
    lastIndex = match.index + token.length;
  }
  if (lastIndex < text.length) nodes.push(text.slice(lastIndex));
  return nodes;
}

function isTableSeparator(line: string): boolean {
  return /^\|?[\s:-]+\|[\s:|-]*$/.test(line.trim()) && line.includes("-");
}

export function Markdown({ content }: { content: string }) {
  const lines = content.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let index = 0;
  let key = 0;

  while (index < lines.length) {
    const line = lines[index];
    if (!line.trim()) {
      index += 1;
      continue;
    }
    if (line.startsWith("```")) {
      const code: string[] = [];
      index += 1;
      while (index < lines.length && !lines[index].startsWith("```")) {
        code.push(lines[index]);
        index += 1;
      }
      index += 1;
      blocks.push(
        <pre key={`code-${key++}`} className="overflow-auto rounded-xl border border-line bg-ink p-3 font-mono text-[11px] leading-relaxed text-white">
          {code.join("\n")}
        </pre>,
      );
      continue;
    }
    const heading = /^(#{1,4})\s+(.*)$/.exec(line);
    if (heading) {
      const level = heading[1].length;
      const text = heading[2].trim();
      const className =
        level === 1
          ? "text-[19px] font-extrabold tracking-tight text-ink"
          : level === 2
            ? "mt-4 text-[15px] font-bold text-ink"
            : "mt-3 text-[13px] font-semibold text-ink";
      blocks.push(
        <p key={`h-${key++}`} className={className}>
          {inline(text, `h-${key}`)}
        </p>,
      );
      index += 1;
      continue;
    }
    if (/^---+$/.test(line.trim())) {
      blocks.push(<hr key={`hr-${key++}`} className="border-line" />);
      index += 1;
      continue;
    }
    if (line.startsWith("> ")) {
      const quote: string[] = [];
      while (index < lines.length && lines[index].startsWith("> ")) {
        quote.push(lines[index].slice(2));
        index += 1;
      }
      blocks.push(
        <blockquote key={`q-${key++}`} className="border-l-2 border-teal/40 pl-3 text-[11.5px] italic text-muted">
          {inline(quote.join(" "), `q-${key}`)}
        </blockquote>,
      );
      continue;
    }
    if (line.trimStart().startsWith("|") && index + 1 < lines.length && isTableSeparator(lines[index + 1])) {
      const header = line.split("|").map((cell) => cell.trim()).filter(Boolean);
      index += 2;
      const rows: string[][] = [];
      while (index < lines.length && lines[index].trimStart().startsWith("|")) {
        rows.push(lines[index].split("|").map((cell) => cell.trim()).slice(1, -1));
        index += 1;
      }
      blocks.push(
        <div key={`table-${key++}`} className="overflow-x-auto rounded-xl border border-line">
          <table className="w-full border-collapse text-[11px]">
            <thead className="bg-surface-muted/50">
              <tr>
                {header.map((cell, cellIndex) => (
                  <th key={cellIndex} className="px-3 py-2 text-left font-bold text-ink">
                    {inline(cell, `th-${cellIndex}`)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, rowIndex) => (
                <tr key={rowIndex} className="border-t border-line">
                  {row.map((cell, cellIndex) => (
                    <td key={cellIndex} className="px-3 py-2 align-top text-muted">
                      {inline(cell, `td-${rowIndex}-${cellIndex}`)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }
    if (/^[-*]\s+/.test(line)) {
      const items: string[] = [];
      while (index < lines.length && /^[-*]\s+/.test(lines[index])) {
        items.push(lines[index].replace(/^[-*]\s+/, ""));
        index += 1;
      }
      blocks.push(
        <ul key={`ul-${key++}`} className="list-disc space-y-1 pl-5 text-[11.5px] leading-relaxed text-muted">
          {items.map((item, itemIndex) => (
            <li key={itemIndex}>{inline(item, `li-${itemIndex}`)}</li>
          ))}
        </ul>,
      );
      continue;
    }
    if (/^\d+\.\s+/.test(line)) {
      const items: string[] = [];
      while (index < lines.length && /^\d+\.\s+/.test(lines[index])) {
        items.push(lines[index].replace(/^\d+\.\s+/, ""));
        index += 1;
      }
      blocks.push(
        <ol key={`ol-${key++}`} className="list-decimal space-y-1 pl-5 text-[11.5px] leading-relaxed text-muted">
          {items.map((item, itemIndex) => (
            <li key={itemIndex}>{inline(item, `oli-${itemIndex}`)}</li>
          ))}
        </ol>,
      );
      continue;
    }
    const paragraph: string[] = [];
    while (
      index < lines.length &&
      lines[index].trim() &&
      !/^(#{1,4})\s+/.test(lines[index]) &&
      !lines[index].startsWith("```") &&
      !/^[-*]\s+/.test(lines[index]) &&
      !/^\d+\.\s+/.test(lines[index]) &&
      !lines[index].startsWith("> ") &&
      !lines[index].trimStart().startsWith("|") &&
      !/^---+$/.test(lines[index].trim())
    ) {
      paragraph.push(lines[index].trim());
      index += 1;
    }
    blocks.push(
      <p key={`p-${key++}`} className="text-[11.5px] leading-relaxed text-muted">
        {inline(paragraph.join(" "), `p-${key}`)}
      </p>,
    );
  }

  return <div className="space-y-2.5">{blocks}</div>;
}
