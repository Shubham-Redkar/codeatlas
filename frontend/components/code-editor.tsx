"use client";

import * as React from "react";
import dynamic from "next/dynamic";
import { Code2, Loader2 } from "lucide-react";

// Loading placeholder while Monaco's client-side bundle loads
function EditorLoadingSkeleton() {
  return (
    <div className="flex h-full min-h-[360px] w-full flex-col items-center justify-center gap-2 rounded-lg border border-border bg-card/60 p-6 text-muted-foreground">
      <Loader2 className="h-6 w-6 animate-spin text-primary" />
      <span className="text-xs font-medium">Initializing Monaco Editor...</span>
    </div>
  );
}

// Dynamically import Monaco Editor to avoid server-side rendering errors
const MonacoEditor = dynamic(() => import("@monaco-editor/react"), {
  ssr: false,
  loading: () => <EditorLoadingSkeleton />,
});

export interface CodeEditorProps {
  value?: string;
  language?: string;
  readOnly?: boolean;
  height?: string | number;
  theme?: "vs-dark" | "light";
  placeholderMessage?: string;
  className?: string;
}

export function CodeEditor({
  value = "",
  language = "plaintext",
  readOnly = true,
  height = "420px",
  theme = "vs-dark",
  placeholderMessage,
  className = "",
}: CodeEditorProps) {
  const [isEditorReady, setIsEditorReady] = React.useState(false);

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

  const showPlaceholder = !value && placeholderMessage;

  return (
    <div
      className={`relative w-full overflow-hidden rounded-lg border border-border bg-[#1e1e1e] shadow-sm ${className}`}
    >
      <div style={{ height }}>
        <MonacoEditor
          height="100%"
          language={language}
          theme={theme}
          value={value}
          options={editorOptions}
          onMount={() => setIsEditorReady(true)}
        />
      </div>

      {/* Non-intrusive empty-state placeholder overlay when no code content is available */}
      {showPlaceholder && isEditorReady && (
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center gap-2 bg-[#1e1e1e]/85 p-6 text-center backdrop-blur-[1px]">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-muted/40 text-muted-foreground">
            <Code2 className="h-5 w-5" />
          </div>
          <p className="max-w-md text-xs font-medium text-muted-foreground leading-relaxed">
            {placeholderMessage}
          </p>
        </div>
      )}
    </div>
  );
}
