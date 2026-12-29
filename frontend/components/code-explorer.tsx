"use client";

import * as React from "react";
import {
  Code2,
  ExternalLink,
  FileCode2,
  Files,
  FolderGit2,
  GitBranch,
  Info,
  Layers,
  Search,
} from "lucide-react";

import { ApiClientError, getRepositoryFileContent, getRepositoryFiles } from "@/lib/api";
import { detectMonacoLanguage } from "@/lib/language-detection";
import {
  normalizeHighlightRange,
  resolvePersistedOrDefaultFile,
  resolveTargetFile,
  type ExplorerSourceTarget,
  type LineHighlightRange,
} from "@/lib/source-navigation";
import type { RepositoryFileItem, RepositoryResponse } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { CodeEditor } from "./code-editor";

export interface CodeExplorerProps {
  activeRepository: RepositoryResponse | null;
  initialTarget?: ExplorerSourceTarget | null;
  persistedFilePath?: string | null;
  onSelectFilePath?: (path: string | null) => void;
  onTargetConsumed?: () => void;
  onNavigateToRepositories: () => void;
  onNavigateToReasoning: () => void;
}

export function CodeExplorer({
  activeRepository,
  initialTarget = null,
  persistedFilePath = null,
  onSelectFilePath,
  onTargetConsumed,
  onNavigateToRepositories,
  onNavigateToReasoning,
}: CodeExplorerProps) {
  const [repositoryFiles, setRepositoryFiles] = React.useState<RepositoryFileItem[]>([]);
  const [isLoadingFiles, setIsLoadingFiles] = React.useState(false);
  const [selectedFile, setSelectedFile] = React.useState<RepositoryFileItem | null>(null);
  const [fileFilter, setFileFilter] = React.useState("");
  const [highlightRange, setHighlightRange] = React.useState<LineHighlightRange | null>(null);
  const [targetError, setTargetError] = React.useState<string | null>(null);

  const [fileContent, setFileContent] = React.useState<string | null>(null);
  const [isLoadingContent, setIsLoadingContent] = React.useState(false);
  const [contentError, setContentError] = React.useState<string | null>(null);
  const [retrievedSha, setRetrievedSha] = React.useState<string | null>(null);

  const pendingTargetRef = React.useRef<ExplorerSourceTarget | null>(initialTarget);
  React.useEffect(() => {
    pendingTargetRef.current = initialTarget;
  }, [initialTarget]);

  const persistedFilePathRef = React.useRef<string | null>(persistedFilePath);
  React.useEffect(() => {
    persistedFilePathRef.current = persistedFilePath;
  }, [persistedFilePath]);

  const applyNavigationTarget = React.useCallback(
    (files: RepositoryFileItem[], target: ExplorerSourceTarget) => {
      const resolved = resolveTargetFile(files, target);
      if (resolved) {
        setTargetError(null);
        setSelectedFile(resolved);
        onSelectFilePath?.(resolved.path);
        setHighlightRange(
          typeof target.startLine === "number"
            ? {
                startLine: target.startLine,
                endLine: target.endLine ?? target.startLine,
              }
            : null,
        );
      } else {
        setSelectedFile(null);
        setHighlightRange(null);
        setTargetError(
          `Target file "${target.filePath}" could not be found in this repository.`,
        );
      }
      onTargetConsumed?.();
    },
    [onSelectFilePath, onTargetConsumed],
  );

  React.useEffect(() => {
    let isSubscribed = true;
    const repoId = activeRepository?.id;
    if (!repoId) {
      queueMicrotask(() => {
        if (!isSubscribed) return;
        setRepositoryFiles([]);
        setSelectedFile(null);
        setHighlightRange(null);
        setTargetError(null);
      });
      return () => {
        isSubscribed = false;
      };
    }

    queueMicrotask(() => {
      if (!isSubscribed) return;
      setIsLoadingFiles(true);
    });

    getRepositoryFiles(repoId)
      .then((files) => {
        if (!isSubscribed) return;
        setRepositoryFiles(files);
        const target = pendingTargetRef.current;
        if (target) {
          applyNavigationTarget(files, target);
        } else {
          const { file, stalePersistedPath } = resolvePersistedOrDefaultFile(
            files,
            persistedFilePathRef.current,
          );
          if (stalePersistedPath) {
            onSelectFilePath?.(null);
          }
          setTargetError(null);
          setHighlightRange(null);
          if (file) {
            setSelectedFile(file);
          }
        }
      })
      .catch(() => {
        if (!isSubscribed) return;
        setRepositoryFiles([]);
      })
      .finally(() => {
        if (isSubscribed) setIsLoadingFiles(false);
      });

    return () => {
      isSubscribed = false;
    };
  }, [activeRepository?.id, applyNavigationTarget, onSelectFilePath]);

  React.useEffect(() => {
    if (!initialTarget || isLoadingFiles || repositoryFiles.length === 0) {
      return;
    }
    let isSubscribed = true;
    queueMicrotask(() => {
      if (isSubscribed) {
        applyNavigationTarget(repositoryFiles, initialTarget);
      }
    });
    return () => {
      isSubscribed = false;
    };
  }, [applyNavigationTarget, initialTarget, isLoadingFiles, repositoryFiles]);

  // Fetch verified source code whenever selected file or repository changes
  React.useEffect(() => {
    let isSubscribed = true;
    const fileId = selectedFile?.id;
    const repoId = activeRepository?.id;

    if (!fileId || !repoId) {
      queueMicrotask(() => {
        if (!isSubscribed) return;
        setFileContent(null);
        setContentError(null);
        setRetrievedSha(null);
        setIsLoadingContent(false);
      });
      return () => {
        isSubscribed = false;
      };
    }

    queueMicrotask(() => {
      if (!isSubscribed) return;
      setIsLoadingContent(true);
      setFileContent(null);
      setRetrievedSha(null);
      setContentError(null);
    });

    getRepositoryFileContent(fileId, repoId)
      .then((data) => {
        if (!isSubscribed) return;
        setFileContent(data.content);
        setRetrievedSha(data.commit_sha || null);
        setContentError(null);
      })
      .catch((err) => {
        if (!isSubscribed) return;
        const msg =
          err instanceof ApiClientError
            ? err.message
            : err instanceof Error
            ? err.message
            : "Failed to retrieve source code.";
        setContentError(msg);
        setFileContent(null);
      })
      .finally(() => {
        if (isSubscribed) {
          setIsLoadingContent(false);
        }
      });

    return () => {
      isSubscribed = false;
    };
  }, [selectedFile?.id, activeRepository?.id]);

  const filteredFiles = React.useMemo(() => {
    if (!fileFilter.trim()) return repositoryFiles;
    const q = fileFilter.toLowerCase();
    return repositoryFiles.filter(
      (f) =>
        f.path.toLowerCase().includes(q) ||
        (f.language && f.language.toLowerCase().includes(q))
    );
  }, [repositoryFiles, fileFilter]);

  // Generous, prominent empty state when no repository is selected
  if (!activeRepository) {
    return (
      <div className="w-full max-w-3xl mx-auto my-8 md:my-14 p-8 md:p-12 text-center rounded-2xl border border-border bg-card/60 shadow-card hover:shadow-hover hover:border-border/80 transition-all duration-200 space-y-6">
        <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-primary/10 text-primary mx-auto ring-1 ring-primary/20">
          <Code2 className="h-8 w-8" />
        </div>

        <div className="space-y-2 max-w-lg mx-auto">
          <h2 className="text-2xl md:text-3xl font-bold tracking-tight text-foreground">
            Your code workspace is waiting
          </h2>
          <p className="text-sm md:text-base text-muted-foreground leading-relaxed">
            Import a repository to explore indexed symbols and access the code intelligence workspace.
          </p>
        </div>

        <div className="pt-2">
          <Button
            onClick={onNavigateToRepositories}
            size="lg"
            className="h-11 px-6 text-sm md:text-base font-medium gap-2 shadow-sm"
          >
            <FolderGit2 className="h-4.5 w-4.5" />
            <span>Go to Repository Ingestion</span>
          </Button>
        </div>

        {/* Feature Context Highlights */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-6 border-t border-border/60 text-left">
          <div className="rounded-xl border border-border/80 bg-muted/20 p-3.5 space-y-1 shadow-2xs hover:shadow-subtle hover:border-border transition-all duration-150">
            <span className="text-xs font-semibold text-foreground block">
              Monaco Code Viewer
            </span>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Read-only high fidelity editor supporting multi-language syntax.
            </p>
          </div>
          <div className="rounded-xl border border-border/80 bg-muted/20 p-3.5 space-y-1 shadow-2xs hover:shadow-subtle hover:border-border transition-all duration-150">
            <span className="text-xs font-semibold text-foreground block">
              AST Symbol Records
            </span>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Functions, classes, and definitions indexed during ingestion.
            </p>
          </div>
          <div className="rounded-xl border border-border/80 bg-muted/20 p-3.5 space-y-1 shadow-2xs hover:shadow-subtle hover:border-border transition-all duration-150">
            <span className="text-xs font-semibold text-foreground block">
              Hybrid Reasoning Ready
            </span>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Query code questions with verified retrieved source evidence.
            </p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6 w-full">
      {/* Studio Header & Repository Context */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-4">
        <div className="space-y-1">
          <h2 className="text-2xl md:text-3xl font-bold tracking-tight text-foreground flex items-center gap-2.5">
            <FileCode2 className="h-6 w-6 text-primary" />
            Code Explorer Studio
          </h2>
          <p className="text-sm md:text-base text-muted-foreground leading-relaxed">
            Professional IDE code viewer workspace &amp; AST symbol intelligence.
          </p>
        </div>

        {/* Real repository context pill */}
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-2 rounded-lg border border-border bg-card px-3.5 py-1.5 text-sm shadow-xs">
            <FolderGit2 className="h-4 w-4 text-primary" />
            <span className="font-semibold text-foreground">
              {activeRepository.name}
            </span>
            <span className="text-muted-foreground flex items-center gap-1">
              <GitBranch className="h-3.5 w-3.5" />
              {activeRepository.branch}
            </span>
            <Badge
              variant="secondary"
              className="font-mono text-xs h-4.5 px-2 ml-1"
            >
              {activeRepository.file_count} indexed files
            </Badge>
          </div>
        </div>
      </div>

      {/* Architectural Notice: Live GitHub source code integration */}
      <div
        className="rounded-xl border border-border bg-muted/40 p-5 space-y-2.5 shadow-xs"
        role="region"
        aria-label="Backend source code retrieval notice"
      >
        <div className="flex items-center gap-2 font-medium text-foreground">
          <Info className="h-4.5 w-4.5 text-primary shrink-0" />
          <span className="text-sm md:text-base font-semibold">
            GitHub Source Code Retrieval Active
          </span>
        </div>
        <p className="text-muted-foreground leading-relaxed pl-6 text-xs md:text-sm">
          Live source code is retrieved via GitHub REST API for commit{" "}
          <span className="font-mono text-primary font-medium">
            {retrievedSha
              ? retrievedSha.slice(0, 7)
              : activeRepository.commit_sha
              ? activeRepository.commit_sha.slice(0, 7)
              : activeRepository.branch}
          </span>
          . Version consistency guarantees strict parity with indexed AST symbols and dependency relationships.
        </p>
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pl-6 pt-1">
          <span className="text-xs md:text-sm text-muted-foreground">
            Retrieved chunk metadata, relevance scores, and verified citations are available via Hybrid Reasoning.
          </span>
          <Button
            variant="outline"
            size="sm"
            onClick={onNavigateToReasoning}
            className="h-8 text-xs font-medium gap-1.5 w-fit"
          >
            <Search className="h-3.5 w-3.5" />
            Query in Hybrid Reasoning
          </Button>
        </div>
      </div>

      {/* Main Professional IDE Workspace Layout */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch min-h-[580px] lg:min-h-[620px]">
        {/* Left: Reserved File Explorer Panel */}
        <div className="lg:col-span-4 xl:col-span-3 flex flex-col rounded-xl border border-border bg-card shadow-card overflow-hidden h-[420px] lg:h-[620px] min-h-[380px]">
          {/* File Explorer Header */}
          <div className="p-3 border-b border-border/70 bg-muted/30 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Files className="h-4 w-4 text-primary" />
              <span className="text-xs font-semibold uppercase tracking-wider text-foreground">
                Explorer
              </span>
            </div>
            <Badge variant="outline" className="font-mono text-[10px] h-4 px-1.5">
              {activeRepository.branch}
            </Badge>
          </div>

          {/* Search filter input */}
          <div className="p-2.5 border-b border-border/50 bg-background/60">
            <div className="relative flex items-center">
              <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 pointer-events-none" />
              <Input
                placeholder="Filter files..."
                value={fileFilter}
                onChange={(e) => setFileFilter(e.target.value)}
                className="h-7 pl-8 text-xs font-mono"
              />
            </div>
          </div>

          {/* Notice: Complete file-tree streaming is forthcoming */}
          <div className="px-3 py-2 bg-muted/20 border-b border-border/40 text-[11px] text-muted-foreground leading-snug">
            <p>
              Browse indexed files in this repository.
            </p>
          </div>

          {/* Scrollable File List */}
          <div className="flex-1 overflow-y-auto p-1.5 divide-y divide-border/30 text-xs">
            {isLoadingFiles ? (
              <div className="py-8 text-center text-xs text-muted-foreground">
                Loading indexed files...
              </div>
            ) : filteredFiles.length > 0 ? (
              filteredFiles.map((file) => {
                const isSelected = selectedFile?.id === file.id;
                return (
                  <button
                    key={file.id}
                    type="button"
                    onClick={() => {
                      setTargetError(null);
                      setHighlightRange(null);
                      setSelectedFile(file);
                      onSelectFilePath?.(file.path);
                    }}
                    className={`w-full text-left px-2 py-1.5 rounded flex items-center justify-between gap-1.5 transition-colors ${
                      isSelected
                        ? "bg-primary/15 text-primary font-medium"
                        : "text-foreground hover:bg-muted/60"
                    }`}
                  >
                    <div className="flex items-center gap-1.5 min-w-0 flex-1">
                      <FileCode2 className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                      <span className="font-mono text-xs truncate">
                        {file.path}
                      </span>
                    </div>
                    {file.language && (
                      <Badge
                        variant="outline"
                        className="text-[9px] h-3.5 font-mono uppercase px-1 shrink-0"
                      >
                        {file.language}
                      </Badge>
                    )}
                  </button>
                );
              })
            ) : (
              <div className="py-8 text-center text-xs text-muted-foreground">
                No indexed files match &quot;{fileFilter}&quot;
              </div>
            )}
          </div>

          {/* File Explorer Status Footer */}
          <div className="p-2 border-t border-border/60 bg-muted/30 text-[11px] font-mono text-muted-foreground flex items-center justify-between">
            <span>{repositoryFiles.length} indexed files</span>
            <span>Read-Only</span>
          </div>
        </div>

        {/* Center/Right: Large Monaco Editor Workspace */}
        <div className="lg:col-span-8 xl:col-span-9 flex flex-col rounded-xl border border-border bg-card shadow-card overflow-hidden min-h-[580px] lg:min-h-[620px]">
          {/* IDE Editor Tab Bar */}
          <div className="px-3 py-2 border-b border-border/70 bg-muted/40 flex items-center justify-between text-xs select-none">
            <div className="flex items-center gap-2">
              <div className="flex items-center gap-1.5 rounded-md border border-border bg-card px-2.5 py-1 text-xs font-mono font-medium text-foreground shadow-2xs">
                <FileCode2 className="h-3.5 w-3.5 text-primary" />
                <span className="truncate max-w-[260px]">
                  {selectedFile?.path || "No file selected"}
                </span>
                <span className="text-muted-foreground text-[10px]">&bull;</span>
                <span className="text-[10px] text-muted-foreground">Read-Only</span>
              </div>
              <span className="text-xs text-muted-foreground hidden sm:inline font-mono">
                {activeRepository.name} / {selectedFile?.path || ""}
              </span>
            </div>

            <div className="flex items-center gap-2">
              {retrievedSha && (
                <Badge variant="secondary" className="text-[10px] h-5 font-mono">
                  ref: {retrievedSha.slice(0, 7)}
                </Badge>
              )}
              <Badge variant="outline" className="text-[10px] h-5 font-mono uppercase">
                {selectedFile ? detectMonacoLanguage(selectedFile.path, selectedFile.language) : "PLAINTEXT"}
              </Badge>
              <span className="text-[11px] text-muted-foreground hidden md:inline font-mono">
                UTF-8
              </span>
            </div>
          </div>

          {/* Monaco Editor Canvas Area */}
          <div className="relative flex-1 w-full min-h-[520px] lg:min-h-[560px] flex flex-col">
            <CodeEditor
              value={selectedFile && !contentError && !targetError ? fileContent : null}
              language={selectedFile ? detectMonacoLanguage(selectedFile.path, selectedFile.language) : "plaintext"}
              readOnly={true}
              height="100%"
              isLoading={isLoadingContent}
              highlightRange={normalizeHighlightRange(
                selectedFile && !contentError && !targetError ? fileContent : null,
                highlightRange?.startLine,
                highlightRange?.endLine,
              )}
              placeholderHeading={
                targetError
                  ? "Target File Not Found"
                  : contentError
                    ? "Source Retrieval Failed"
                    : "No Source File Selected"
              }
              placeholderMessage={
                targetError ||
                contentError ||
                "Select an indexed file on the left to view its verified source code in the Monaco editor."
              }
              onNavigateToReasoning={onNavigateToReasoning}
              onNavigateToRepositories={onNavigateToRepositories}
              className="border-0 rounded-none shadow-none"
            />
          </div>

          {/* IDE Bottom Status Bar */}
          <div className="px-3 py-1.5 border-t border-border/60 bg-muted/30 text-[11px] font-mono text-muted-foreground flex items-center justify-between select-none">
            <div className="flex items-center gap-3">
              <span>Ln 1, Col 1</span>
              <span>Spaces: 4</span>
              <span>UTF-8</span>
              <span className="text-primary font-medium">Read-Only</span>
              {fileContent !== null && selectedFile && !contentError && (
                <span className="hidden sm:inline">
                  {fileContent === "" ? "0 lines" : `${fileContent.split("\n").length} lines`}
                </span>
              )}
            </div>
            <div className="flex items-center gap-2">
              <span className="hidden sm:inline">Monaco Engine</span>
              <span>&bull;</span>
              <span>{activeRepository.name}</span>
            </div>
          </div>
        </div>
      </div>

      {/* Repository Context Summary Card Grid */}
      <Card className="shadow-card hover:shadow-hover transition-all duration-200">
        <CardHeader className="pb-3 border-b border-border/60">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Layers className="h-4.5 w-4.5 text-primary" />
              <CardTitle className="text-sm font-semibold uppercase tracking-wider">
                Ingested Repository Metadata
              </CardTitle>
            </div>
            <span className="text-xs text-muted-foreground font-mono">
              Verified Repository Context
            </span>
          </div>
        </CardHeader>
        <CardContent className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-4 text-xs font-mono pt-4">
          <div className="space-y-1 rounded-xl border border-border bg-muted/20 p-3.5 shadow-2xs hover:shadow-subtle hover:border-border/80 transition-all duration-150">
            <span className="text-xs text-muted-foreground block font-sans">
              Repository Name
            </span>
            <span className="text-sm md:text-base font-semibold text-foreground truncate block">
              {activeRepository.name}
            </span>
          </div>

          <div className="space-y-1 rounded-xl border border-border bg-muted/20 p-3.5 shadow-2xs hover:shadow-subtle hover:border-border/80 transition-all duration-150">
            <span className="text-xs text-muted-foreground block font-sans">
              Active Branch
            </span>
            <span className="text-sm md:text-base text-foreground truncate block">
              {activeRepository.branch}
            </span>
          </div>

          <div className="space-y-1 rounded-xl border border-border bg-muted/20 p-3.5 shadow-2xs hover:shadow-subtle hover:border-border/80 transition-all duration-150">
            <span className="text-xs text-muted-foreground block font-sans">
              Indexed Files
            </span>
            <span className="text-sm md:text-base text-foreground block">
              {activeRepository.file_count} files
            </span>
          </div>

          <div className="space-y-1 rounded-xl border border-border bg-muted/20 p-3.5 shadow-2xs hover:shadow-subtle hover:border-border/80 transition-all duration-150">
            <span className="text-xs text-muted-foreground block font-sans">
              Git Origin URL
            </span>
            <a
              href={activeRepository.url}
              target="_blank"
              rel="noopener noreferrer"
              className="text-primary hover:underline flex items-center gap-1 truncate text-xs md:text-sm font-sans"
            >
              <span className="truncate">{activeRepository.url}</span>
              <ExternalLink className="h-3.5 w-3.5 shrink-0" />
            </a>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
