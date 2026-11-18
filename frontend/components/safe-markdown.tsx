"use client";

import * as React from "react";

interface SafeMarkdownProps {
  content: string;
  className?: string;
}

/**
 * Safely parse inline Markdown spans (inline code, bold, italic) into React nodes.
 * Escapes all HTML characters by never using dangerouslySetInnerHTML.
 */
function renderInline(text: string): React.ReactNode[] {
  const elements: React.ReactNode[] = [];
  // Tokenize by inline code `...`, bold **...**, and italic *...*
  const pattern = /(`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*)/g;
  const parts = text.split(pattern);

  parts.forEach((part, idx) => {
    if (!part) return;

    if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
      elements.push(
        <code
          key={idx}
          className="rounded bg-muted px-1.5 py-0.5 font-mono text-[12px] font-medium text-primary"
        >
          {part.slice(1, -1)}
        </code>
      );
    } else if (part.startsWith("**") && part.endsWith("**") && part.length >= 4) {
      elements.push(
        <strong key={idx} className="font-semibold text-foreground">
          {part.slice(2, -2)}
        </strong>
      );
    } else if (part.startsWith("*") && part.endsWith("*") && part.length >= 2) {
      elements.push(
        <em key={idx} className="italic text-foreground">
          {part.slice(1, -1)}
        </em>
      );
    } else {
      elements.push(<span key={idx}>{part}</span>);
    }
  });

  return elements;
}

/**
 * Safe, zero-dependency Markdown renderer that prevents HTML injection while styling
 * headings, code blocks, lists, blockquotes, and paragraphs.
 */
export function SafeMarkdown({ content, className = "" }: SafeMarkdownProps) {
  if (!content || !content.trim()) {
    return null;
  }

  const lines = content.split("\n");
  const nodes: React.ReactNode[] = [];

  let inCodeBlock = false;
  let codeBlockLines: string[] = [];
  let codeBlockLang = "";

  let inList = false;
  let listItems: React.ReactNode[] = [];
  let listType: "ul" | "ol" = "ul";

  const flushList = () => {
    if (inList && listItems.length > 0) {
      const ListTag = listType;
      nodes.push(
        <ListTag
          key={`list-${nodes.length}`}
          className={`space-y-1 my-2.5 text-sm leading-relaxed pl-5 ${
            listType === "ul" ? "list-disc" : "list-decimal"
          }`}
        >
          {listItems}
        </ListTag>
      );
      listItems = [];
      inList = false;
    }
  };

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const trimmed = line.trim();

    // Code block fences
    if (trimmed.startsWith("```")) {
      flushList();
      if (inCodeBlock) {
        // End of code block
        nodes.push(
          <div
            key={`code-${nodes.length}`}
            className="my-3 overflow-hidden rounded-lg border border-border bg-muted/60"
          >
            {codeBlockLang && (
              <div className="border-b border-border bg-muted/90 px-3 py-1 font-mono text-[11px] text-muted-foreground uppercase">
                {codeBlockLang}
              </div>
            )}
            <pre className="overflow-x-auto p-3 font-mono text-xs leading-relaxed text-foreground">
              <code>{codeBlockLines.join("\n")}</code>
            </pre>
          </div>
        );
        codeBlockLines = [];
        codeBlockLang = "";
        inCodeBlock = false;
      } else {
        // Start of code block
        inCodeBlock = true;
        codeBlockLang = trimmed.slice(3).trim();
      }
      continue;
    }

    if (inCodeBlock) {
      codeBlockLines.push(line);
      continue;
    }

    // Empty line separates blocks
    if (trimmed === "") {
      flushList();
      continue;
    }

    // Headings
    if (trimmed.startsWith("#### ")) {
      flushList();
      nodes.push(
        <h4
          key={`h4-${nodes.length}`}
          className="text-sm font-semibold tracking-tight text-foreground mt-3 mb-1.5"
        >
          {renderInline(trimmed.slice(5))}
        </h4>
      );
      continue;
    }

    if (trimmed.startsWith("### ")) {
      flushList();
      nodes.push(
        <h3
          key={`h3-${nodes.length}`}
          className="text-base font-semibold tracking-tight text-foreground mt-4 mb-2"
        >
          {renderInline(trimmed.slice(4))}
        </h3>
      );
      continue;
    }

    if (trimmed.startsWith("## ")) {
      flushList();
      nodes.push(
        <h2
          key={`h2-${nodes.length}`}
          className="text-lg font-bold tracking-tight text-foreground mt-5 mb-2.5 border-b border-border/60 pb-1"
        >
          {renderInline(trimmed.slice(3))}
        </h2>
      );
      continue;
    }

    if (trimmed.startsWith("# ")) {
      flushList();
      nodes.push(
        <h1
          key={`h1-${nodes.length}`}
          className="text-xl font-bold tracking-tight text-foreground mt-5 mb-3 border-b border-border pb-1.5"
        >
          {renderInline(trimmed.slice(2))}
        </h1>
      );
      continue;
    }

    // Blockquote
    if (trimmed.startsWith("> ")) {
      flushList();
      nodes.push(
        <blockquote
          key={`quote-${nodes.length}`}
          className="my-2 border-l-2 border-primary/50 pl-3 italic text-muted-foreground text-sm"
        >
          {renderInline(trimmed.slice(2))}
        </blockquote>
      );
      continue;
    }

    // Unordered List (- or *)
    const ulMatch = trimmed.match(/^[-*]\s+(.+)$/);
    if (ulMatch) {
      if (!inList || listType !== "ul") {
        flushList();
        inList = true;
        listType = "ul";
      }
      listItems.push(
        <li key={`li-${listItems.length}`}>{renderInline(ulMatch[1])}</li>
      );
      continue;
    }

    // Ordered List (1. 2. etc.)
    const olMatch = trimmed.match(/^(\d+)\.\s+(.+)$/);
    if (olMatch) {
      if (!inList || listType !== "ol") {
        flushList();
        inList = true;
        listType = "ol";
      }
      listItems.push(
        <li key={`li-${listItems.length}`}>{renderInline(olMatch[2])}</li>
      );
      continue;
    }

    // Regular Paragraph
    flushList();
    nodes.push(
      <p
        key={`p-${nodes.length}`}
        className="my-2 text-sm leading-relaxed text-foreground break-words"
      >
        {renderInline(trimmed)}
      </p>
    );
  }

  // Flush remaining lists or unclosed code blocks
  flushList();
  if (inCodeBlock && codeBlockLines.length > 0) {
    nodes.push(
      <pre
        key={`code-unclosed-${nodes.length}`}
        className="my-3 overflow-x-auto rounded-lg border border-border bg-muted/60 p-3 font-mono text-xs leading-relaxed text-foreground"
      >
        <code>{codeBlockLines.join("\n")}</code>
      </pre>
    );
  }

  return <div className={`space-y-1 max-w-full overflow-hidden ${className}`}>{nodes}</div>;
}
