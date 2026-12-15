import type { ReactNode } from "react";

function renderInline(text: string, keyPrefix: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, index) => {
    const key = `${keyPrefix}-${index}`;
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={key} className="font-semibold text-slate-900 dark:text-white">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code
          key={key}
          className="rounded bg-slate-100 px-1 py-0.5 font-mono text-[0.9em] text-indigo-600 dark:bg-slate-800 dark:text-indigo-300"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <span key={key}>{part}</span>;
  });
}

/** Minimal Markdown renderer for AI reports without external dependencies. */
export function MarkdownReport({ markdown }: { markdown: string }) {
  const lines = markdown.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let listItems: string[] = [];
  let listKey = 0;

  const flushList = () => {
    if (listItems.length === 0) return;
    blocks.push(
      <ul key={`ul-${listKey++}`} className="my-2 space-y-1.5 pl-5">
        {listItems.map((item, index) => (
          <li
            key={`li-${listKey}-${index}`}
            className="list-disc text-sm leading-6 text-slate-600 dark:text-slate-300"
          >
            {renderInline(item, `li-${listKey}-${index}`)}
          </li>
        ))}
      </ul>,
    );
    listItems = [];
  };

  lines.forEach((rawLine, lineIndex) => {
    const line = rawLine.trimEnd();
    const trimmed = line.trim();
    if (!trimmed) {
      flushList();
      return;
    }
    const heading = /^(#{1,6})\s+(.*)$/.exec(trimmed);
    if (heading) {
      flushList();
      const level = heading[1].length;
      const content = renderInline(heading[2], `h-${lineIndex}`);
      if (level === 1) {
        blocks.push(
          <h2
            key={`h-${lineIndex}`}
            className="mb-3 text-xl font-bold text-slate-900 dark:text-white"
          >
            {content}
          </h2>,
        );
      } else if (level === 2) {
        blocks.push(
          <h3
            key={`h-${lineIndex}`}
            className="mb-2 mt-4 text-base font-semibold text-slate-900 dark:text-white"
          >
            {content}
          </h3>,
        );
      } else {
        blocks.push(
          <h4
            key={`h-${lineIndex}`}
            className="mb-1.5 mt-3 text-sm font-semibold text-slate-800 dark:text-slate-100"
          >
            {content}
          </h4>,
        );
      }
      return;
    }
    if (trimmed.startsWith(">")) {
      flushList();
      blocks.push(
        <blockquote
          key={`q-${lineIndex}`}
          className="my-2 border-l-2 border-indigo-400/60 pl-3 text-xs italic text-slate-500 dark:text-slate-400"
        >
          {renderInline(trimmed.replace(/^>\s?/, ""), `q-${lineIndex}`)}
        </blockquote>,
      );
      return;
    }
    const listMatch = /^[-*]\s+(.*)$/.exec(trimmed);
    if (listMatch) {
      listItems.push(listMatch[1]);
      return;
    }
    const orderedMatch = /^\d+\.\s+(.*)$/.exec(trimmed);
    if (orderedMatch) {
      listItems.push(orderedMatch[1]);
      return;
    }
    if (/^[-*_]{3,}$/.test(trimmed)) {
      flushList();
      blocks.push(
        <hr
          key={`hr-${lineIndex}`}
          className="my-3 border-slate-200 dark:border-slate-700"
        />,
      );
      return;
    }
    flushList();
    blocks.push(
      <p
        key={`p-${lineIndex}`}
        className="my-1.5 text-sm leading-6 text-slate-600 dark:text-slate-300"
      >
        {renderInline(trimmed, `p-${lineIndex}`)}
      </p>,
    );
  });
  flushList();

  return <div className="max-w-none">{blocks}</div>;
}
