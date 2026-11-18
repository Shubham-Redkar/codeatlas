"use client";

import * as React from "react";
import {
  Code2,
  ExternalLink,
  FileCode2,
  FolderGit2,
  GitBranch,
  Info,
  Layers,
  Search,
} from "lucide-react";

import type { RepositoryResponse } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { CodeEditor } from "./code-editor";

export interface CodeExplorerProps {
  activeRepository: RepositoryResponse | null;
  onNavigateToRepositories: () => void;
  onNavigateToReasoning: () => void;
}

export function CodeExplorer({
  activeRepository,
  onNavigateToRepositories,
  onNavigateToReasoning,
}: CodeExplorerProps) {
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
            Monaco Editor code viewing workspace &amp; AST symbol intelligence.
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

      {/* Architectural Limitation Notice (Honest backend boundary explanation) */}
      <div
        className="rounded-xl border border-border bg-muted/40 p-5 space-y-2.5 shadow-xs"
        role="region"
        aria-label="Backend source persistence boundary notice"
      >
        <div className="flex items-center gap-2 font-medium text-foreground">
          <Info className="h-4.5 w-4.5 text-primary shrink-0" />
          <span className="text-sm md:text-base font-semibold">
            Architecture Notice: Source Content Availability
          </span>
        </div>
        <p className="text-muted-foreground leading-relaxed pl-6 text-xs md:text-sm">
          The CodeAtlas backend performs AST parsing, symbol extraction, and vector embedding during ingestion, but cleans up temporary clones without persisting full source files. Complete source file streaming and interactive file trees are planned for a subsequent backend phase.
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

      {/* Main Monaco Editor Workspace Studio */}
      <div className="space-y-3">
        {/* Editor Workbench Bar */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-1 text-sm">
          <div className="flex items-center gap-2 text-muted-foreground">
            <Code2 className="h-4.5 w-4.5 text-primary" />
            <span className="font-medium text-foreground text-sm">
              Monaco Code Viewer
            </span>
            <span>&bull;</span>
            <Badge variant="outline" className="text-xs h-4.5 font-mono">
              Read-Only
            </Badge>
          </div>
          <div className="flex items-center gap-2 text-xs font-mono text-muted-foreground">
            <span>Repository Context:</span>
            <code className="bg-muted px-2 py-0.5 rounded text-xs break-all">
              {activeRepository.id.slice(0, 8)}...
            </code>
          </div>
        </div>

        {/* Monaco Editor Container */}
        <div className="h-[360px] sm:h-[450px] lg:h-[540px] w-full">
          <CodeEditor
            value=""
            readOnly={true}
            height="100%"
            placeholderMessage="No source file selected. Complete source file streaming is not yet exposed by the backend API. The editor is initialized in read-only mode for upcoming file viewer integration."
          />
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
