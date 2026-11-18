"use client";

import * as React from "react";
import {
  Code2,
  FileCode2,
  FolderGit2,
  GitFork,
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
import { RepositoryIngestionForm } from "./repository-ingestion-form";

export type WorkspaceSection =
  | "repositories"
  | "explorer"
  | "graph"
  | "reasoning";

interface SectionMeta {
  id: WorkspaceSection;
  title: string;
  icon: React.ComponentType<{ className?: string }>;
  isImplemented: boolean;
  plannedPhase: string;
}

const SECTIONS: SectionMeta[] = [
  {
    id: "repositories",
    title: "Repositories",
    icon: FolderGit2,
    isImplemented: true,
    plannedPhase: "Phase 7 Task 3 (Active)",
  },
  {
    id: "explorer",
    title: "Code Explorer",
    icon: FileCode2,
    isImplemented: false,
    plannedPhase: "Phase 7 Task 4",
  },
  {
    id: "graph",
    title: "Dependency Graph",
    icon: GitFork,
    isImplemented: false,
    plannedPhase: "Phase 7 Task 5",
  },
  {
    id: "reasoning",
    title: "Hybrid Reasoning",
    icon: Search,
    isImplemented: false,
    plannedPhase: "Phase 7 Task 6",
  },
];

export function WorkspaceShell() {
  const [activeSection, setActiveSection] =
    React.useState<WorkspaceSection>("repositories");
  const [activeRepository, setActiveRepository] =
    React.useState<RepositoryResponse | null>(null);

  const handleRepositoryIngested = (repo: RepositoryResponse) => {
    setActiveRepository(repo);
  };

  const currentSectionMeta =
    SECTIONS.find((s) => s.id === activeSection) || SECTIONS[0];

  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      {/* Top Application Header */}
      <header className="sticky top-0 z-50 flex h-14 items-center justify-between border-b border-border bg-background/80 px-4 md:px-6 backdrop-blur-sm">
        {/* Brand */}
        <div className="flex items-center gap-3">
          <div className="flex h-8 w-8 items-center justify-center rounded-md bg-primary text-primary-foreground shadow-sm">
            <Code2 className="h-5 w-5" />
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-base font-semibold tracking-tight">CodeAtlas</span>
            <span className="rounded bg-muted px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground uppercase tracking-wider">
              Workspace
            </span>
          </div>
        </div>

        {/* Center / Active Repository Indicator */}
        <div className="hidden sm:flex items-center">
          {activeRepository ? (
            <div className="flex items-center gap-2 rounded-full border border-border bg-muted/40 px-3 py-1 text-xs">
              <FolderGit2 className="h-3.5 w-3.5 text-primary" />
              <span className="font-semibold text-foreground truncate max-w-[160px]">
                {activeRepository.name}
              </span>
              <span className="text-muted-foreground">({activeRepository.branch})</span>
              <Badge variant="secondary" className="font-mono text-[10px] h-4 px-1.5">
                {activeRepository.file_count} files
              </Badge>
            </div>
          ) : (
            <span className="text-xs text-muted-foreground italic">
              No repository selected
            </span>
          )}
        </div>

        {/* Backend Connectivity Status */}
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-1.5 rounded-full border border-border px-2.5 py-1 text-xs text-muted-foreground">
            <span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />
            <span className="hidden md:inline font-mono text-[11px]">/api/backend</span>
            <span className="md:hidden text-[11px]">Online</span>
          </div>
        </div>
      </header>

      {/* Navigation Bar / Tabs */}
      <div className="border-b border-border bg-muted/20 px-4 md:px-6">
        <nav
          className="flex items-center gap-1 overflow-x-auto py-2 scrollbar-none"
          aria-label="Workspace sections"
        >
          {SECTIONS.map((section) => {
            const Icon = section.icon;
            const isActive = activeSection === section.id;

            return (
              <button
                key={section.id}
                type="button"
                onClick={() => setActiveSection(section.id)}
                className={`flex items-center gap-2 px-3 py-1.5 rounded-md text-xs font-medium transition-colors whitespace-nowrap ${
                  isActive
                    ? "bg-primary text-primary-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground hover:bg-muted/60"
                }`}
                aria-current={isActive ? "page" : undefined}
              >
                <Icon className="h-3.5 w-3.5" />
                <span>{section.title}</span>
                {!section.isImplemented && (
                  <span
                    className={`text-[10px] px-1 py-0.2 rounded font-normal ${
                      isActive
                        ? "bg-primary-foreground/20 text-primary-foreground"
                        : "bg-muted text-muted-foreground"
                    }`}
                  >
                    Soon
                  </span>
                )}
              </button>
            );
          })}
        </nav>
      </div>

      {/* Central Workspace Area */}
      <main className="flex-1 px-4 md:px-6 py-8 max-w-6xl mx-auto w-full flex flex-col gap-8">
        {/* Active Section: Repositories (Functional Initial View) */}
        {activeSection === "repositories" && (
          <div className="space-y-6">
            <div className="space-y-1">
              <h2 className="text-xl font-semibold tracking-tight">
                Repository Management
              </h2>
              <p className="text-xs text-muted-foreground">
                Import and index a codebase to generate AST symbol records and cross-file dependency topologies.
              </p>
            </div>

            <RepositoryIngestionForm
              activeRepository={activeRepository}
              onSuccess={handleRepositoryIngested}
              onResetActive={() => setActiveRepository(null)}
            />
          </div>
        )}

        {/* Planned Section: Code Explorer (Phase 7 Task 4) */}
        {activeSection === "explorer" && (
          <div className="space-y-6">
            <div className="space-y-1">
              <h2 className="text-xl font-semibold tracking-tight">Code Explorer</h2>
              <p className="text-xs text-muted-foreground">
                Browse file hierarchies and inspect syntax-highlighted source code.
              </p>
            </div>

            <Card className="border-dashed">
              <CardHeader className="text-center items-center pb-2">
                <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-muted text-muted-foreground mb-2">
                  <FileCode2 className="h-6 w-6" />
                </div>
                <CardTitle className="text-base">Code Explorer Forthcoming</CardTitle>
                <CardDescription className="max-w-md text-xs">
                  This section will feature Monaco Editor integration for syntax-highlighted
                  browsing, line-accurate citation jump points, and symbol definition inspection.
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-col items-center gap-3 text-center pb-6">
                <Badge variant="outline" className="text-xs font-mono">
                  Scheduled for Phase 7 Task 4
                </Badge>
                {activeRepository ? (
                  <p className="text-xs text-muted-foreground">
                    Active repository: <span className="font-semibold text-foreground">{activeRepository.name}</span> ({activeRepository.id})
                  </p>
                ) : (
                  <div className="pt-2">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setActiveSection("repositories")}
                      className="gap-1.5"
                    >
                      <FolderGit2 className="h-3.5 w-3.5" />
                      Ingest a repository first
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        )}

        {/* Planned Section: Dependency Graph (Phase 7 Task 5) */}
        {activeSection === "graph" && (
          <div className="space-y-6">
            <div className="space-y-1">
              <h2 className="text-xl font-semibold tracking-tight">Dependency Graph</h2>
              <p className="text-xs text-muted-foreground">
                Inspect file import topologies and symbol cross-reference graphs.
              </p>
            </div>

            <Card className="border-dashed">
              <CardHeader className="text-center items-center pb-2">
                <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-muted text-muted-foreground mb-2">
                  <GitFork className="h-6 w-6" />
                </div>
                <CardTitle className="text-base">Dependency Graph Forthcoming</CardTitle>
                <CardDescription className="max-w-md text-xs">
                  This section will feature interactive React Flow node-link topologies,
                  visualizing direct and transitive dependencies and blast radius impact.
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-col items-center gap-3 text-center pb-6">
                <Badge variant="outline" className="text-xs font-mono">
                  Scheduled for Phase 7 Task 5
                </Badge>
                {activeRepository ? (
                  <p className="text-xs text-muted-foreground">
                    Active repository: <span className="font-semibold text-foreground">{activeRepository.name}</span> ({activeRepository.id})
                  </p>
                ) : (
                  <div className="pt-2">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setActiveSection("repositories")}
                      className="gap-1.5"
                    >
                      <FolderGit2 className="h-3.5 w-3.5" />
                      Ingest a repository first
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        )}

        {/* Planned Section: Hybrid Reasoning (Phase 7 Task 6) */}
        {activeSection === "reasoning" && (
          <div className="space-y-6">
            <div className="space-y-1">
              <h2 className="text-xl font-semibold tracking-tight">Hybrid Reasoning</h2>
              <p className="text-xs text-muted-foreground">
                Natural language query answering with deterministic citation validation.
              </p>
            </div>

            <Card className="border-dashed">
              <CardHeader className="text-center items-center pb-2">
                <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-muted text-muted-foreground mb-2">
                  <Search className="h-6 w-6" />
                </div>
                <CardTitle className="text-base">Hybrid Reasoning Forthcoming</CardTitle>
                <CardDescription className="max-w-md text-xs">
                  This section will enable natural language questions about the codebase,
                  combining dense embeddings, BM25 retrieval, and Ollama reasoning with validated citations.
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-col items-center gap-3 text-center pb-6">
                <Badge variant="outline" className="text-xs font-mono">
                  Scheduled for Phase 7 Task 6
                </Badge>
                {activeRepository ? (
                  <p className="text-xs text-muted-foreground">
                    Active repository: <span className="font-semibold text-foreground">{activeRepository.name}</span> ({activeRepository.id})
                  </p>
                ) : (
                  <div className="pt-2">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setActiveSection("repositories")}
                      className="gap-1.5"
                    >
                      <FolderGit2 className="h-3.5 w-3.5" />
                      Ingest a repository first
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        )}
      </main>

      {/* Footer */}
      <footer className="border-t border-border py-4 px-4 md:px-6 text-center text-xs text-muted-foreground">
        <p>CodeAtlas Phase 7 &bull; {currentSectionMeta.plannedPhase}</p>
      </footer>
    </div>
  );
}
