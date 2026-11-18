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
  CardDescription,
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
  // If no repository is selected, render empty state with navigation prompt
  if (!activeRepository) {
    return (
      <Card className="border-dashed max-w-2xl mx-auto my-8">
        <CardHeader className="text-center items-center pb-2">
          <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-muted text-muted-foreground mb-2">
            <FolderGit2 className="h-6 w-6" />
          </div>
          <CardTitle className="text-base font-semibold">
            No Repository Selected
          </CardTitle>
          <CardDescription className="max-w-md text-xs">
            Code Explorer requires an ingested repository context to establish the code viewing workspace.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex justify-center pb-6 pt-2">
          <Button
            onClick={onNavigateToRepositories}
            size="sm"
            className="gap-2 text-xs"
          >
            <FolderGit2 className="h-4 w-4" />
            Go to Repository Ingestion
          </Button>
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="flex flex-col gap-6 w-full">
      {/* Studio Header & Repository Context */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-4">
        <div>
          <h2 className="text-xl font-semibold tracking-tight flex items-center gap-2">
            <FileCode2 className="h-5 w-5 text-primary" />
            Code Explorer Studio
          </h2>
          <p className="text-xs text-muted-foreground">
            Monaco Editor code viewing workspace &amp; AST symbol intelligence.
          </p>
        </div>

        {/* Real repository context pill */}
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-2 rounded-lg border border-border bg-card px-3 py-1.5 text-xs shadow-xs">
            <FolderGit2 className="h-3.5 w-3.5 text-primary" />
            <span className="font-semibold text-foreground">
              {activeRepository.name}
            </span>
            <span className="text-muted-foreground flex items-center gap-1">
              <GitBranch className="h-3 w-3" />
              {activeRepository.branch}
            </span>
            <Badge
              variant="secondary"
              className="font-mono text-[10px] h-4 px-1.5 ml-1"
            >
              {activeRepository.file_count} indexed files
            </Badge>
          </div>
        </div>
      </div>

      {/* Architectural Limitation Notice (Honest backend boundary explanation) */}
      <div
        className="rounded-lg border border-border bg-muted/40 p-4 text-xs space-y-2 shadow-xs"
        role="region"
        aria-label="Backend source persistence boundary notice"
      >
        <div className="flex items-center gap-2 font-medium text-foreground">
          <Info className="h-4 w-4 text-primary shrink-0" />
          <span className="text-xs font-semibold">
            Architecture Notice: Source Content Availability
          </span>
        </div>
        <p className="text-muted-foreground leading-relaxed pl-6 text-[11px]">
          The CodeAtlas backend performs AST parsing, symbol extraction, and vector embedding during ingestion, but cleans up temporary clones without persisting full source files. Complete source file streaming and interactive file trees are planned for a subsequent backend phase.
        </p>
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pl-6 pt-1">
          <span className="text-[11px] text-muted-foreground">
            Retrieved chunk metadata, relevance scores, and verified citations are available via Hybrid Reasoning.
          </span>
          <Button
            variant="outline"
            size="sm"
            onClick={onNavigateToReasoning}
            className="h-7 text-xs gap-1.5 w-fit"
          >
            <Search className="h-3 w-3" />
            Query in Hybrid Reasoning
          </Button>
        </div>
      </div>

      {/* Main Monaco Editor Workspace Studio */}
      <div className="space-y-2.5">
        {/* Editor Workbench Bar */}
        <div className="flex items-center justify-between px-1">
          <div className="flex items-center gap-2 text-xs text-muted-foreground">
            <Code2 className="h-4 w-4 text-primary" />
            <span className="font-medium text-foreground">Monaco Code Viewer</span>
            <span>&bull;</span>
            <Badge variant="outline" className="text-[10px] h-4 font-mono">
              Read-Only
            </Badge>
          </div>
          <div className="flex items-center gap-2 text-[11px] font-mono text-muted-foreground">
            <span>Repository Context:</span>
            <code className="bg-muted px-1.5 py-0.5 rounded text-[10px]">
              {activeRepository.id.slice(0, 8)}...
            </code>
          </div>
        </div>

        {/* Monaco Editor Container */}
        <CodeEditor
          value=""
          readOnly={true}
          height="520px"
          placeholderMessage="No source file selected. Complete source file streaming is not yet exposed by the backend API. The editor is initialized in read-only mode for upcoming file viewer integration."
        />
      </div>

      {/* Repository Context Summary Card Grid */}
      <Card className="shadow-xs">
        <CardHeader className="pb-3 border-b border-border/60">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Layers className="h-4 w-4 text-primary" />
              <CardTitle className="text-xs font-semibold uppercase tracking-wider">
                Ingested Repository Metadata
              </CardTitle>
            </div>
            <span className="text-[11px] text-muted-foreground font-mono">
              Verified SQLite Record
            </span>
          </div>
        </CardHeader>
        <CardContent className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-4 text-xs font-mono pt-4">
          <div className="space-y-1 rounded-md border border-border bg-muted/20 p-3">
            <span className="text-[11px] text-muted-foreground block font-sans">
              Repository Name
            </span>
            <span className="font-semibold text-foreground truncate block">
              {activeRepository.name}
            </span>
          </div>

          <div className="space-y-1 rounded-md border border-border bg-muted/20 p-3">
            <span className="text-[11px] text-muted-foreground block font-sans">
              Active Branch
            </span>
            <span className="text-foreground truncate block">
              {activeRepository.branch}
            </span>
          </div>

          <div className="space-y-1 rounded-md border border-border bg-muted/20 p-3">
            <span className="text-[11px] text-muted-foreground block font-sans">
              Indexed Files
            </span>
            <span className="text-foreground block">
              {activeRepository.file_count} files
            </span>
          </div>

          <div className="space-y-1 rounded-md border border-border bg-muted/20 p-3">
            <span className="text-[11px] text-muted-foreground block font-sans">
              Git Origin URL
            </span>
            <a
              href={activeRepository.url}
              target="_blank"
              rel="noopener noreferrer"
              className="text-primary hover:underline flex items-center gap-1 truncate"
            >
              <span className="truncate">{activeRepository.url}</span>
              <ExternalLink className="h-3 w-3 shrink-0" />
            </a>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
