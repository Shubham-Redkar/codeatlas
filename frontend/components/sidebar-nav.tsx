"use client";

import * as React from "react";
import {
  Code2,
  FileCode2,
  FolderGit2,
  GitFork,
  Layers,
  Search,
  Sparkles,
  X,
} from "lucide-react";

import {
  WORKSPACE_NAV_CONFIG,
  type WorkspaceSection,
  type NavItemConfig,
} from "@/lib/navigation";
import type { RepositoryResponse } from "@/lib/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

export { type WorkspaceSection };

const ICON_MAP: Record<NavItemConfig["iconName"], React.ComponentType<{ className?: string }>> = {
  FolderGit2,
  FileCode2,
  GitFork,
  Search,
};

interface SidebarNavProps {
  activeSection: WorkspaceSection;
  onSelectSection: (section: WorkspaceSection) => void;
  activeRepository: RepositoryResponse | null;
  isOpenMobile: boolean;
  onCloseMobile: () => void;
}

export function SidebarNav({
  activeSection,
  onSelectSection,
  activeRepository,
  isOpenMobile,
  onCloseMobile,
}: SidebarNavProps) {
  const navContent = (
    <div className="flex h-full flex-col justify-between p-4 bg-sidebar text-sidebar-foreground border-r border-sidebar-border">
      {/* Top Section: Brand, Active Workspace, Navigation Items */}
      <div className="space-y-6">
        {/* Brand Header */}
        <div className="flex items-center justify-between pb-3 border-b border-sidebar-border/60">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-sm shadow-primary/20 ring-1 ring-primary/40">
              <Code2 className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-bold tracking-tight text-base text-foreground">
                  CodeAtlas
                </span>
                <span className="rounded bg-primary/10 text-primary dark:bg-primary/20 px-1.5 py-0.5 text-xs font-mono font-medium">
                  v1.0
                </span>
              </div>
              <p className="text-xs text-muted-foreground">
                Code Intelligence Platform
              </p>
            </div>
          </div>

          {/* Close button for mobile drawer */}
          <div className="md:hidden">
            <Button
              variant="ghost"
              size="icon-sm"
              onClick={onCloseMobile}
              aria-label="Close navigation sidebar"
            >
              <X className="h-4 w-4" />
            </Button>
          </div>
        </div>

        {/* Active Repository Widget in Sidebar */}
        <div className="rounded-xl border border-border bg-card/60 p-3.5 shadow-subtle hover:border-border/80 hover:shadow-card transition-all duration-200">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs font-mono uppercase tracking-wider text-muted-foreground flex items-center gap-1.5">
              <Layers className="h-3.5 w-3.5 text-primary" />
              Active Workspace
            </span>
            {activeRepository && (
              <span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />
            )}
          </div>

          {activeRepository ? (
            <div className="space-y-1.5">
              <p className="text-sm font-semibold text-foreground truncate">
                {activeRepository.name}
              </p>
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <span className="font-mono truncate max-w-[120px]">
                  {activeRepository.branch}
                </span>
                <span>&bull;</span>
                <Badge
                  variant="secondary"
                  className="font-mono text-xs h-4 px-1.5 font-normal"
                >
                  {activeRepository.file_count} files
                </Badge>
              </div>
            </div>
          ) : (
            <div className="text-xs text-muted-foreground leading-relaxed">
              No repository selected.
              <button
                type="button"
                onClick={() => {
                  onSelectSection("repositories");
                  onCloseMobile();
                }}
                className="block text-primary hover:underline font-medium not-italic mt-1"
              >
                Ingest repository &rarr;
              </button>
            </div>
          )}
        </div>

        {/* Navigation Items List */}
        <div className="space-y-1.5">
          <span className="text-xs font-mono uppercase tracking-wider text-muted-foreground px-2.5 block mb-2">
            Workspace
          </span>

          <nav className="space-y-1" aria-label="Main Navigation">
            {WORKSPACE_NAV_CONFIG.map((item) => {
              const Icon = ICON_MAP[item.iconName];
              const isActive = activeSection === item.id;

              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => {
                    onSelectSection(item.id);
                    onCloseMobile();
                  }}
                  className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition-all duration-150 text-left group cursor-pointer ${
                    isActive
                      ? "bg-primary text-primary-foreground shadow-subtle font-semibold"
                      : "text-muted-foreground hover:text-foreground hover:bg-muted/70 hover:shadow-2xs active:translate-y-px font-medium"
                  }`}
                  aria-current={isActive ? "page" : undefined}
                >
                  <Icon
                    className={`h-4.5 w-4.5 shrink-0 transition-colors ${
                      isActive
                        ? "text-primary-foreground"
                        : "text-muted-foreground group-hover:text-primary"
                    }`}
                  />
                  <div className="flex-1">
                    <span className="block font-medium leading-tight">
                      {item.title}
                    </span>
                    <span
                      className={`block text-xs leading-normal mt-0.5 ${
                        isActive
                          ? "text-primary-foreground/80 font-normal"
                          : "text-muted-foreground font-normal"
                      }`}
                    >
                      {item.description}
                    </span>
                  </div>
                </button>
              );
            })}
          </nav>
        </div>
      </div>

      {/* Sidebar Footer: Engine Specs & Status */}
      <div className="pt-4 border-t border-sidebar-border/60 space-y-2">
        <div className="flex items-center justify-between text-xs text-muted-foreground">
          <span className="flex items-center gap-1.5 font-medium">
            <Sparkles className="h-3.5 w-3.5 text-primary" />
            CodeAtlas Platform
          </span>
          <span className="font-mono text-xs text-muted-foreground/80">Dev</span>
        </div>
        <p className="text-xs text-muted-foreground/80 leading-relaxed">
          Vector search, dependency graphs, &amp; validated LLM reasoning.
        </p>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop Persistent Left Sidebar */}
      <aside className="hidden md:flex md:w-72 md:shrink-0 md:flex-col fixed inset-y-0 left-0 z-30">
        {navContent}
      </aside>

      {/* Mobile Backdrop & Drawer */}
      {isOpenMobile && (
        <div className="md:hidden fixed inset-0 z-50 flex">
          {/* Backdrop */}
          <div
            className="fixed inset-0 bg-background/80 backdrop-blur-xs transition-opacity"
            onClick={onCloseMobile}
            aria-hidden="true"
          />

          {/* Drawer Content */}
          <div className="relative flex w-full max-w-xs flex-1 flex-col shadow-xl z-50">
            {navContent}
          </div>
        </div>
      )}
    </>
  );
}
