"use client";

import * as React from "react";
import {
  FileCode2,
  FolderGit2,
  GitBranch,
  GitFork,
  Menu,
  Search,
  Settings,
} from "lucide-react";

import {
  SETTINGS_NAV_ITEM,
  WORKSPACE_NAV_CONFIG,
  type WorkspaceSection,
} from "@/lib/navigation";
import type { ExplorerSourceTarget } from "@/lib/source-navigation";
import type { RepositoryResponse } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ThemeToggle } from "./theme-toggle";
import { BackendConnectionIndicator } from "./backend-connection-indicator";
import { SidebarNav } from "./sidebar-nav";
import { RepositoryIngestionForm } from "./repository-ingestion-form";
import { ReasoningInterface } from "./reasoning-interface";
import { CodeExplorer } from "./code-explorer";
import { DependencyGraph } from "./dependency-graph";
import { AccountSettings } from "./account-settings";
import { useAuth } from "@/lib/auth-context";

const SECTION_ICONS = {
  repositories: FolderGit2,
  explorer: FileCode2,
  graph: GitFork,
  reasoning: Search,
  settings: Settings,
};

function readSectionFromUrl(): WorkspaceSection {
  if (typeof window === "undefined") return "repositories";
  const param = new URLSearchParams(window.location.search).get("section");
  if (
    param === "repositories" ||
    param === "explorer" ||
    param === "graph" ||
    param === "reasoning" ||
    param === "settings"
  ) {
    return param;
  }
  return "repositories";
}

export function WorkspaceShell() {
  const { isAuthenticated } = useAuth();
  const [activeSection, setActiveSection] =
    React.useState<WorkspaceSection>(readSectionFromUrl);
  const [activeRepository, setActiveRepository] =
    React.useState<RepositoryResponse | null>(null);
  const [explorerTarget, setExplorerTarget] =
    React.useState<ExplorerSourceTarget | null>(null);
  const [selectedExplorerFilePath, setSelectedExplorerFilePath] =
    React.useState<string | null>(null);
  const [isMobileNavOpen, setIsMobileNavOpen] = React.useState(false);
  const [isSidebarCollapsed, setIsSidebarCollapsed] = React.useState(false);

  // Restore activeRepository from localStorage on client mount only if authenticated
  React.useEffect(() => {
    let isMounted = true;
    if (!isAuthenticated) {
      queueMicrotask(() => {
        if (isMounted) {
          setActiveRepository(null);
          setExplorerTarget(null);
          setSelectedExplorerFilePath(null);
        }
      });
      try {
        localStorage.removeItem("codeatlas-active-repo");
      } catch {
        // Ignore localStorage errors
      }
      return () => {
        isMounted = false;
      };
    }

    try {
      const stored = localStorage.getItem("codeatlas-active-repo");
      if (stored) {
        const parsed = JSON.parse(stored);
        if (parsed && typeof parsed === "object" && parsed.id) {
          queueMicrotask(() => {
            if (isMounted) {
              setActiveRepository(parsed);
            }
          });
        }
      }
    } catch {
      // Ignore localStorage errors
    }
    return () => {
      isMounted = false;
    };
  }, [isAuthenticated]);

  // Initialize responsive sidebar collapse state on tablet screens (768px <= width < 1024px)
  React.useEffect(() => {
    const handleResize = () => {
      if (typeof window !== "undefined") {
        if (window.innerWidth >= 768 && window.innerWidth < 1024) {
          setIsSidebarCollapsed(true);
        } else if (window.innerWidth >= 1024) {
          setIsSidebarCollapsed(false);
        }
      }
    };
    handleResize();
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, []);

  const handleRepositoryIngested = (repo: RepositoryResponse) => {
    setActiveRepository(repo);
    setExplorerTarget(null);
    setSelectedExplorerFilePath(null);
    try {
      localStorage.setItem("codeatlas-active-repo", JSON.stringify(repo));
    } catch {
      // Ignore localStorage errors
    }
  };

  const handleResetActiveRepo = () => {
    setActiveRepository(null);
    setExplorerTarget(null);
    setSelectedExplorerFilePath(null);
    try {
      localStorage.removeItem("codeatlas-active-repo");
    } catch {
      // Ignore localStorage errors
    }
  };

  const currentNavItem =
    [...WORKSPACE_NAV_CONFIG, SETTINGS_NAV_ITEM].find(
      (item) => item.id === activeSection,
    ) || WORKSPACE_NAV_CONFIG[0];
  const SectionIcon = SECTION_ICONS[currentNavItem.id];

  const handleSelectSection = React.useCallback((section: WorkspaceSection) => {
    setActiveSection(section);
    if (typeof window !== "undefined") {
      const url = new URL(window.location.href);
      if (section === "repositories") {
        url.searchParams.delete("section");
      } else {
        url.searchParams.set("section", section);
      }
      const nextUrl = `${url.pathname}${url.search}${url.hash}`;
      window.history.replaceState(null, "", nextUrl);
    }
  }, []);

  const handleOpenSourceInExplorer = React.useCallback(
    (target: ExplorerSourceTarget) => {
      setExplorerTarget(target);
      handleSelectSection("explorer");
    },
    [handleSelectSection],
  );

  const handleExplorerTargetConsumed = React.useCallback(() => {
    setExplorerTarget(null);
  }, []);

  React.useEffect(() => {
    const handlePopState = () => {
      setActiveSection(readSectionFromUrl());
    };
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  return (
    <div className="min-h-screen bg-background text-foreground flex">
      {/* Persistent Left Sidebar Navigation */}
      <SidebarNav
        activeSection={activeSection}
        onSelectSection={handleSelectSection}
        activeRepository={activeRepository}
        isOpenMobile={isMobileNavOpen}
        onCloseMobile={() => setIsMobileNavOpen(false)}
        isCollapsed={isSidebarCollapsed}
        onToggleCollapse={() => setIsSidebarCollapsed((prev) => !prev)}
      />

      {/* Main Content Area (Offset by Sidebar on Desktop) */}
      <div
        className={`flex-1 flex flex-col min-h-screen min-w-0 transition-all duration-200 ${
          isSidebarCollapsed ? "md:pl-[72px]" : "md:pl-72"
        }`}
      >
        {/* Sticky Top Workspace Header */}
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between border-b border-border bg-background/80 px-3 sm:px-4 md:px-6 lg:px-8 backdrop-blur-md">
          {/* Left: Mobile Nav Toggle & Breadcrumbs */}
          <div className="flex items-center gap-2 sm:gap-3 min-w-0">
            <Button
              variant="outline"
              size="icon-sm"
              onClick={() => setIsMobileNavOpen(true)}
              className="md:hidden shrink-0"
              aria-label="Open navigation sidebar"
            >
              <Menu className="h-4 w-4" />
            </Button>

            <div className="flex items-center gap-1.5 sm:gap-2 text-sm min-w-0">
              <span className="font-semibold text-muted-foreground hidden sm:inline">
                CodeAtlas
              </span>
              <span className="text-muted-foreground/60 hidden sm:inline">/</span>
              <span className="font-medium text-foreground tracking-tight flex items-center gap-1.5 truncate">
                <SectionIcon className="h-4 w-4 text-primary shrink-0" />
                <span className="truncate">{currentNavItem.title}</span>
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
          <div className="flex items-center gap-1.5 sm:gap-2.5 shrink-0">
            {/* Backend connectivity indicator */}
            <BackendConnectionIndicator />

            {/* Exactly One Dark/Light Theme Toggle */}
            <ThemeToggle />
          </div>
        </header>

        {/* Dynamic Studio Workspace Viewport */}
        <main className="flex-1 p-3.5 sm:p-5 md:p-6 lg:py-6 lg:px-8 max-w-7xl w-full mx-auto flex flex-col gap-6 min-w-0">
          {/* Section: Repositories */}
          {activeSection === "repositories" && (
            <div className="space-y-5">
              <div className="space-y-1">
                <h1 className="text-2xl md:text-3xl font-bold tracking-tight text-foreground">
                  Repository Ingestion &amp; Codebase Indexing
                </h1>
                <p className="text-sm md:text-base text-muted-foreground leading-normal">
                  Import a Git repository to parse symbols, construct module import topologies, and build semantic code embeddings.
                </p>
              </div>

              <RepositoryIngestionForm
                activeRepository={activeRepository}
                onSuccess={handleRepositoryIngested}
                onResetActive={handleResetActiveRepo}
                onNavigateToSection={(section) => setActiveSection(section)}
              />
            </div>
          )}

          {/* Section: Code Explorer */}
          {activeSection === "explorer" && (
            <CodeExplorer
              key={activeRepository?.id || "none"}
              activeRepository={activeRepository}
              initialTarget={explorerTarget}
              persistedFilePath={selectedExplorerFilePath}
              onSelectFilePath={setSelectedExplorerFilePath}
              onTargetConsumed={handleExplorerTargetConsumed}
              onNavigateToRepositories={() => handleSelectSection("repositories")}
              onNavigateToReasoning={() => handleSelectSection("reasoning")}
            />
          )}

          {/* Section: Dependency Graph */}
          {activeSection === "graph" && (
            <DependencyGraph
              key={activeRepository?.id || "none"}
              activeRepository={activeRepository}
              onNavigateToRepositories={() => handleSelectSection("repositories")}
              onNavigateToReasoning={() => handleSelectSection("reasoning")}
            />
          )}

          {/* Section: Hybrid Reasoning */}
          {activeSection === "reasoning" && (
            <ReasoningInterface
              key={activeRepository?.id || "none"}
              activeRepository={activeRepository}
              onNavigateToRepositories={() => handleSelectSection("repositories")}
              onOpenSourceInExplorer={handleOpenSourceInExplorer}
            />
          )}

          {/* Section: Account Settings */}
          {activeSection === "settings" && <AccountSettings />}
        </main>

        {/* Subtle, Truthful Platform Footer */}
        <footer className="border-t border-border py-4 px-3 sm:px-4 md:px-6 lg:px-8 bg-card/40 text-xs text-muted-foreground">
          <div className="max-w-7xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-2 text-center sm:text-left">
            <div className="flex items-center gap-2">
              <span className="font-semibold text-foreground tracking-tight">CodeAtlas</span>
              <span>&bull;</span>
              <span>Developer Code Intelligence Platform</span>
            </div>
            <div className="text-xs text-muted-foreground/90">
              Deterministic Code Intelligence &bull; Verified Citations
            </div>
          </div>
        </footer>
      </div>
    </div>
  );
}
