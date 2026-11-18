"use client";

import * as React from "react";
import {
  FileCode2,
  FolderGit2,
  GitBranch,
  GitFork,
  Menu,
  Search,
} from "lucide-react";

import {
  WORKSPACE_NAV_CONFIG,
  type WorkspaceSection,
} from "@/lib/navigation";
import type { RepositoryResponse } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ThemeToggle } from "./theme-toggle";
import { SidebarNav } from "./sidebar-nav";
import { RepositoryIngestionForm } from "./repository-ingestion-form";
import { ReasoningInterface } from "./reasoning-interface";
import { CodeExplorer } from "./code-explorer";
import { DependencyGraph } from "./dependency-graph";

const SECTION_ICONS = {
  repositories: FolderGit2,
  explorer: FileCode2,
  graph: GitFork,
  reasoning: Search,
};

export function WorkspaceShell() {
  const [activeSection, setActiveSection] =
    React.useState<WorkspaceSection>("repositories");
  const [activeRepository, setActiveRepository] =
    React.useState<RepositoryResponse | null>(null);
  const [isMobileNavOpen, setIsMobileNavOpen] = React.useState(false);

  const handleRepositoryIngested = (repo: RepositoryResponse) => {
    setActiveRepository(repo);
  };

  const currentNavItem =
    WORKSPACE_NAV_CONFIG.find((item) => item.id === activeSection) ||
    WORKSPACE_NAV_CONFIG[0];
  const SectionIcon = SECTION_ICONS[currentNavItem.id];

  return (
    <div className="min-h-screen bg-background text-foreground flex">
      {/* Persistent Left Sidebar Navigation */}
      <SidebarNav
        activeSection={activeSection}
        onSelectSection={(section) => setActiveSection(section)}
        activeRepository={activeRepository}
        isOpenMobile={isMobileNavOpen}
        onCloseMobile={() => setIsMobileNavOpen(false)}
      />

      {/* Main Content Area (Offset by Sidebar on Desktop) */}
      <div className="flex-1 md:pl-64 flex flex-col min-h-screen min-w-0">
        {/* Sticky Top Workspace Header */}
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between border-b border-border bg-background/80 px-4 md:px-8 backdrop-blur-md">
          {/* Left: Mobile Nav Toggle & Breadcrumbs */}
          <div className="flex items-center gap-3">
            <Button
              variant="outline"
              size="icon-sm"
              onClick={() => setIsMobileNavOpen(true)}
              className="md:hidden"
              aria-label="Open navigation sidebar"
            >
              <Menu className="h-4 w-4" />
            </Button>

            <div className="flex items-center gap-2 text-xs">
              <span className="font-semibold text-muted-foreground hidden sm:inline">
                CodeAtlas
              </span>
              <span className="text-muted-foreground/60 hidden sm:inline">/</span>
              <span className="font-medium text-foreground tracking-tight flex items-center gap-1.5">
                <SectionIcon className="h-4 w-4 text-primary" />
                {currentNavItem.title}
              </span>
            </div>
          </div>

          {/* Center: Selected Repository Context (Desktop) */}
          <div className="hidden lg:flex items-center">
            {activeRepository ? (
              <div className="flex items-center gap-2 rounded-full border border-border bg-muted/30 px-3 py-1 text-xs shadow-2xs">
                <FolderGit2 className="h-3.5 w-3.5 text-primary" />
                <span className="font-medium text-foreground truncate max-w-[160px]">
                  {activeRepository.name}
                </span>
                <span className="text-muted-foreground flex items-center gap-0.5">
                  <GitBranch className="h-3 w-3" />
                  {activeRepository.branch}
                </span>
                <Badge
                  variant="secondary"
                  className="font-mono text-[10px] h-4 px-1.5 ml-0.5"
                >
                  {activeRepository.file_count} files
                </Badge>
              </div>
            ) : (
              <span className="text-xs text-muted-foreground/80 italic">
                No active repository selected
              </span>
            )}
          </div>

          {/* Right: Actions, Backend Health Indicator & Theme Toggle */}
          <div className="flex items-center gap-2.5">
            {/* Backend connectivity indicator */}
            <div className="flex items-center gap-1.5 rounded-full border border-border bg-muted/40 px-2.5 py-1 text-xs text-muted-foreground shadow-2xs">
              <span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />
              <span className="hidden sm:inline font-mono text-[11px]">
                /api/backend
              </span>
              <span className="sm:hidden text-[11px]">Online</span>
            </div>

            {/* Exactly One Dark/Light Theme Toggle */}
            <ThemeToggle />
          </div>
        </header>

        {/* Dynamic Studio Workspace Viewport */}
        <main className="flex-1 p-4 md:p-8 max-w-7xl w-full mx-auto flex flex-col gap-8">
          {/* Section: Repositories */}
          {activeSection === "repositories" && (
            <div className="space-y-6">
              <div className="space-y-1">
                <h1 className="text-xl font-semibold tracking-tight text-foreground">
                  Repository Ingestion &amp; AST Indexing
                </h1>
                <p className="text-xs text-muted-foreground">
                  Import a public Git codebase to parse symbols, construct module import topologies, and build dense vector embeddings.
                </p>
              </div>

              <RepositoryIngestionForm
                activeRepository={activeRepository}
                onSuccess={handleRepositoryIngested}
                onResetActive={() => setActiveRepository(null)}
                onNavigateToSection={(section) => setActiveSection(section)}
              />
            </div>
          )}

          {/* Section: Code Explorer */}
          {activeSection === "explorer" && (
            <CodeExplorer
              key={activeRepository?.id || "none"}
              activeRepository={activeRepository}
              onNavigateToRepositories={() => setActiveSection("repositories")}
              onNavigateToReasoning={() => setActiveSection("reasoning")}
            />
          )}

          {/* Section: Dependency Graph */}
          {activeSection === "graph" && (
            <DependencyGraph
              key={activeRepository?.id || "none"}
              activeRepository={activeRepository}
              onNavigateToRepositories={() => setActiveSection("repositories")}
              onNavigateToReasoning={() => setActiveSection("reasoning")}
            />
          )}

          {/* Section: Hybrid Reasoning */}
          {activeSection === "reasoning" && (
            <ReasoningInterface
              key={activeRepository?.id || "none"}
              activeRepository={activeRepository}
              onNavigateToRepositories={() => setActiveSection("repositories")}
            />
          )}
        </main>

        {/* Refined Platform Status Bar / Footer */}
        <footer className="border-t border-border py-3 px-4 md:px-8 bg-card/40 text-xs text-muted-foreground">
          <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="font-semibold text-foreground tracking-tight">CodeAtlas</span>
              <span>&bull;</span>
              <span className="font-mono text-[11px]">
                Engine: SQLite AST &bull; pgvector &bull; Ollama
              </span>
            </div>
            <div className="text-[11px] text-muted-foreground/80">
              Deterministic Code Intelligence &bull; Verified Citations
            </div>
          </div>
        </footer>
      </div>
    </div>
  );
}
