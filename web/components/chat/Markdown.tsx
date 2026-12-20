"use client";

import { memo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeHighlight from "rehype-highlight";

function CopyablePre({ children }: { children?: React.ReactNode }) {
  const ref = useRef<HTMLPreElement | null>(null);
  const [copied, setCopied] = useState(false);

  async function copy() {
    const text = ref.current?.innerText || "";
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard blocked — the code is still selectable */
    }
  }

  return (
    <div className="group/pre relative my-3">
      <pre
        ref={ref}
        className="overflow-x-auto rounded-xl border border-line bg-[#FAF9F5] px-3.5 py-3 text-[12.5px] leading-relaxed text-ink"
      >
        {children}
      </pre>
      <button
        type="button"
        onClick={copy}
        aria-label={copied ? "Code copied" : "Copy code"}
        className="absolute right-2 top-2 rounded-md border border-line bg-surface/95 px-2 py-1 text-[10.5px] font-medium text-muted opacity-0 shadow-sm transition-opacity hover:text-ink focus-visible:opacity-100 group-hover/pre:opacity-100"
      >
        {copied ? "Copied" : "Copy"}
      </button>
    </div>
  );
}

function ChatMarkdownInner({ content }: { content: string }) {
  return (
    <div className="chat-markdown text-[14.5px] leading-[1.7] text-ink">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[[rehypeHighlight, { detect: true, ignoreMissing: true }]]}
        components={{
          h1: ({ children }) => <h1 className="mb-2 mt-4 text-[19px] font-semibold tracking-[-0.01em]">{children}</h1>,
          h2: ({ children }) => <h2 className="mb-1.5 mt-4 text-[16.5px] font-semibold tracking-[-0.01em]">{children}</h2>,
          h3: ({ children }) => <h3 className="mb-1 mt-3 text-[15px] font-semibold">{children}</h3>,
          h4: ({ children }) => <h4 className="mb-1 mt-3 text-[14px] font-semibold">{children}</h4>,
          p: ({ children }) => <p className="my-2 whitespace-pre-wrap first:mt-0 last:mb-0">{children}</p>,
          ul: ({ children }) => <ul className="my-2 list-disc space-y-1 pl-5 marker:text-muted">{children}</ul>,
          ol: ({ children }) => <ol className="my-2 list-decimal space-y-1 pl-5 marker:text-muted">{children}</ol>,
          li: ({ children }) => <li className="pl-0.5">{children}</li>,
          strong: ({ children }) => <strong className="font-semibold text-ink">{children}</strong>,
          em: ({ children }) => <em className="italic">{children}</em>,
          a: ({ children, href }) => (
            <a
              href={href}
              target="_blank"
              rel="noreferrer"
              className="font-medium text-accent underline decoration-accent/30 underline-offset-2 hover:decoration-accent"
            >
              {children}
            </a>
          ),
          blockquote: ({ children }) => (
            <blockquote className="my-3 border-l-2 border-line pl-3 text-muted">{children}</blockquote>
          ),
          hr: () => <hr className="my-4 border-line" />,
          table: ({ children }) => (
            <div className="my-3 overflow-x-auto rounded-lg border border-line">
              <table className="w-full min-w-[420px] border-collapse text-left text-[12.5px]">{children}</table>
            </div>
          ),
          thead: ({ children }) => <thead className="bg-canvas/80 text-[10.5px] uppercase tracking-[0.06em] text-muted">{children}</thead>,
          th: ({ children }) => <th className="border-b border-line px-3 py-2 font-medium">{children}</th>,
          td: ({ children }) => <td className="border-b border-line/60 px-3 py-2 align-top">{children}</td>,
          pre: ({ children }) => <CopyablePre>{children}</CopyablePre>,
          code: ({ className, children }) => {
            const isBlock = Boolean(className?.includes("language-")) || String(children).includes("\n");
            if (isBlock) return <code className={className}>{children}</code>;
            return (
              <code className="rounded-[5px] bg-[#F1EFE9] px-1.5 py-0.5 font-mono text-[0.88em] text-ink">
                {children}
              </code>
            );
          },
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}

/**
 * Markdown answers are long and re-render on every streamed delta; memo keeps older
 * messages from re-parsing while the latest one streams.
 */
const ChatMarkdown = memo(ChatMarkdownInner);
export default ChatMarkdown;
