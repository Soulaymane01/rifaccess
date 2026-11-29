"use client";
// Small, safe Markdown renderer for the assistant answers (no raw HTML).
import type { ReactNode } from "react";

function inline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\((?:https?:\/\/|mailto:)[^)]+\))/g;
  let last = 0, m: RegExpExecArray | null, key = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const token = m[0];
    if (token.startsWith("**")) out.push(<strong key={key++}>{token.slice(2, -2)}</strong>);
    else if (token.startsWith("`")) out.push(<code key={key++}>{token.slice(1, -1)}</code>);
    else {
      const link = token.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
      if (link) out.push(<a key={key++} href={link[2]} target="_blank" rel="noreferrer noopener">{link[1]}</a>);
    }
    last = m.index + token.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

const isList = (line: string) => /^[-*]\s+/.test(line);
const isOrdered = (line: string) => /^\d+\.\s+/.test(line);
const isHeading = (line: string) => /^#{1,4}\s+/.test(line);
const isRule = (line: string) => /^---+$/.test(line.trim());
const isTableRow = (line: string) => line.includes("|") && line.trim().startsWith("|");

export default function Markdown({ text }: { text: string }) {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0, key = 0;

  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }

    if (line.trim().startsWith("```")) {
      const code: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith("```")) code.push(lines[i++]);
      i++;
      blocks.push(<pre key={key++}><code>{code.join("\n")}</code></pre>);
      continue;
    }

    if (isHeading(line)) {
      const level = Math.min(4, (line.match(/^#+/) ?? ["#"])[0].length);
      const content = line.replace(/^#{1,4}\s+/, "");
      const H = `h${level}` as "h1" | "h2" | "h3" | "h4";
      blocks.push(<H key={key++}>{inline(content)}</H>);
      i++;
      continue;
    }

    if (isRule(line)) { blocks.push(<hr key={key++} />); i++; continue; }

    if (line.trim().startsWith(">")) {
      const quote: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith(">")) quote.push(lines[i++].replace(/^>\s?/, ""));
      blocks.push(<blockquote key={key++}>{inline(quote.join(" "))}</blockquote>);
      continue;
    }

    if (isList(line)) {
      const items: string[] = [];
      while (i < lines.length && isList(lines[i])) items.push(lines[i++].replace(/^[-*]\s+/, ""));
      blocks.push(<ul key={key++}>{items.map((x, j) => <li key={j}>{inline(x)}</li>)}</ul>);
      continue;
    }

    if (isOrdered(line)) {
      const items: string[] = [];
      while (i < lines.length && isOrdered(lines[i])) items.push(lines[i++].replace(/^\d+\.\s+/, ""));
      blocks.push(<ol key={key++}>{items.map((x, j) => <li key={j}>{inline(x)}</li>)}</ol>);
      continue;
    }

    if (isTableRow(line) && i + 1 < lines.length && /^\s*\|?[\s:|-]+\|?\s*$/.test(lines[i + 1])) {
      const cells = (row: string) => row.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const head = cells(lines[i]);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && isTableRow(lines[i])) rows.push(cells(lines[i++]));
      blocks.push(
        <div className="md-table-wrap" key={key++}>
          <table><thead><tr>{head.map((c, j) => <th key={j}>{inline(c)}</th>)}</tr></thead>
            <tbody>{rows.map((r, ri) => <tr key={ri}>{r.map((c, ci) => <td key={ci}>{inline(c)}</td>)}</tr>)}</tbody>
          </table>
        </div>,
      );
      continue;
    }

    const paragraph: string[] = [];
    while (i < lines.length && lines[i].trim() && !isHeading(lines[i]) && !isList(lines[i]) && !isOrdered(lines[i]) &&
      !lines[i].trim().startsWith("```") && !lines[i].trim().startsWith(">") && !isRule(lines[i]) && !isTableRow(lines[i])) {
      paragraph.push(lines[i++]);
    }
    if (paragraph.length) {
      blocks.push(<p key={key++}>{paragraph.map((x, j) => <span key={j}>{j > 0 && <br />}{inline(x)}</span>)}</p>);
    }
  }

  return <div className="md">{blocks}</div>;
}
