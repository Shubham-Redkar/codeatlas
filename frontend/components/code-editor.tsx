"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import { Code2, FolderGit2, Loader2, Search } from "lucide-react";

import type { OnMount } from "@monaco-editor/react";

import { normalizeHighlightRange, type LineHighlightRange } from "@/lib/source-navigation";
import { useTheme } from "./theme-provider";
import { Button } from "@/components/ui/button";

// Loading placeholder while Monaco's client-side bundle loads
function EditorLoadingSkeleton() {
  return (
    <div className="flex h-full min-h-[560px] w-full flex-col items-center justify-center gap-3 rounded-lg border border-border bg-card/60 p-6 text-muted-foreground">
      <Loader2 className="h-6 w-6 animate-spin text-primary" />
      <span className="text-xs font-medium font-mono">Initializing Monaco Editor...</span>
    </div>
  );
}

// Dynamically import Monaco Editor to avoid server-side rendering errors
const MonacoEditor = dynamic(() => import("@monaco-editor/react"), {
  ssr: false,
  loading: () => <EditorLoadingSkeleton />,
});

export interface CodeEditorProps {
  value?: string | null;
  language?: string;
  readOnly?: boolean;
  height?: string | number;
  theme?: "vs-dark" | "vs" | "light";
  placeholderHeading?: string;
  placeholderMessage?: string;
  isLoading?: boolean;
  onNavigateToReasoning?: () => void;
  onNavigateToRepositories?: () => void;
  highlightRange?: LineHighlightRange | null;
  className?: string;
}

export function CodeEditor({
  value,
  language = "plaintext",
  readOnly = true,
  height = "100%",
  theme,
  placeholderHeading = "No Source File Selected",
  placeholderMessage = "Your repository has been indexed for code intelligence, but complete source file viewing is not currently exposed through the backend API.",
  isLoading = false,
  onNavigateToReasoning,
  onNavigateToRepositories,
  highlightRange = null,
  className = "",
}: CodeEditorProps) {
  const { theme: appTheme } = useTheme();
  const [isEditorReady, setIsEditorReady] = React.useState(false);
  const editorRef = React.useRef<Parameters<OnMount>[0] | null>(null);
  const monacoRef = React.useRef<Parameters<OnMount>[1] | null>(null);
  const decorationIdsRef = React.useRef<string[]>([]);

  const applyHighlight = React.useCallback(
    (
      nextValue: string | null | undefined,
      range: LineHighlightRange | null | undefined,
    ) => {
      const editor = editorRef.current;
      const monaco = monacoRef.current;
      if (!editor || !monaco) return;

      const validated = normalizeHighlightRange(
        nextValue,
        range?.startLine,
        range?.endLine,
      );

      if (!validated) {
        if (decorationIdsRef.current.length > 0) {
          decorationIdsRef.current = editor.deltaDecorations(
            decorationIdsRef.current,
            [],
          );
        }
        return;
      }

      decorationIdsRef.current = editor.deltaDecorations(
        decorationIdsRef.current,
        [
          {
            range: new monaco.Range(
              validated.startLine,
              1,
              validated.endLine,
              1,
            ),
            options: {
              isWholeLine: true,
              className: "codeatlas-monaco-highlight-line",
              linesDecorationsClassName: "codeatlas-monaco-highlight-glyph",
            },
          },
        ],
      );
      editor.revealLineInCenter(validated.startLine);
    },
    [],
  );

  React.useEffect(() => {
    if (!isEditorReady) return;
    applyHighlight(value, highlightRange);
  }, [applyHighlight, highlightRange, isEditorReady, value]);

  const handleEditorMount: OnMount = React.useCallback(
    (editor, monaco) => {
      editorRef.current = editor;
      monacoRef.current = monaco;
      setIsEditorReady(true);
    },
    [],
  );

  // Synchronize Monaco theme with the workspace theme ("vs-dark" vs "vs") unless explicitly overridden
  const effectiveTheme =
    theme || (appTheme === "dark" ? "vs-dark" : "vs");

  const isDarkTheme = effectiveTheme === "vs-dark";

  const editorOptions = React.useMemo(
    () => ({
      readOnly,
      domReadOnly: readOnly,
      lineNumbers: "on" as const,
      automaticLayout: true,
      fontSize: 13,
      fontFamily:
        "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, 'Liberation Mono', monospace",
      minimap: { enabled: false },
      scrollBeyondLastLine: false,
      wordWrap: "on" as const,
      tabSize: 2,
      renderLineHighlight: "all" as const,
      folding: true,
      padding: { top: 12, bottom: 12 },
      contextmenu: false,
    }),
    [readOnly]
  );

  const showPlaceholder = value === null || value === undefined;

  return (
    <div
      className={`relative w-full h-full min-h-[560px] flex flex-col overflow-hidden rounded-xl border border-border transition-colors shadow-card ${
        isDarkTheme ? "bg-[#1e1e1e]" : "bg-[#fffffe]"
      } ${className}`}
      style={{
        height: height || "100%",
        minHeight: typeof height === "number" ? height : 560,
      }}
    >
      <div className="relative flex-1 w-full h-full min-h-[560px]">
        <MonacoEditor
          height="100%"
          language={language}
          theme={effectiveTheme}
          value={value ?? ""}
          options={editorOptions}
          onMount={handleEditorMount}
        />
      </div>

      {/* Loading overlay when source content is being retrieved */}
      {isLoading && (
        <div
          className={`absolute inset-0 z-20 flex flex-col items-center justify-center gap-3 backdrop-blur-xs transition-colors select-none ${
            isDarkTheme ? "bg-[#1e1e1e]/85" : "bg-[#ffffff]/85"
          }`}
        >
          <Loader2 className="h-7 w-7 animate-spin text-primary" />
          <div className="text-center space-y-1">
            <p className="text-xs font-mono font-medium text-foreground">
              Retrieving verified source code...
            </p>
            <p className="text-[11px] text-muted-foreground font-mono">
              Fetching from repository commit via CodeAtlas backend
            </p>
          </div>
        </div>
      )}

      {/* Professional IDE empty-state placeholder overlay when no code content is available */}
      {showPlaceholder && isEditorReady && (
        <div
          className={`pointer-events-auto absolute inset-0 flex flex-col items-center justify-center gap-4 p-8 text-center backdrop-blur-xs transition-colors select-none ${
            isDarkTheme ? "bg-[#1e1e1e]/90" : "bg-[#ffffff]/90"
          }`}
        >
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-primary/10 text-primary ring-1 ring-primary/20 shadow-xs">
            <Code2 className="h-7 w-7" />
          </div>
          <div className="space-y-1.5 max-w-md">
            <h3 className="text-base font-semibold text-foreground tracking-tight">
              {placeholderHeading}
            </h3>
            <p className="text-xs text-muted-foreground leading-relaxed">
              {placeholderMessage}
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-2.5 pt-1">
            {onNavigateToReasoning && (
              <Button
                type="button"
                variant="default"
                size="sm"
                onClick={onNavigateToReasoning}
                className="h-8 text-xs font-medium gap-1.5 shadow-2xs"
              >
                <Search className="h-3.5 w-3.5" />
                Query in Hybrid Reasoning
              </Button>
            )}
            {onNavigateToRepositories && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={onNavigateToRepositories}
                className="h-8 text-xs font-medium gap-1.5"
              >
                <FolderGit2 className="h-3.5 w-3.5" />
                Repository Ingestion
              </Button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
