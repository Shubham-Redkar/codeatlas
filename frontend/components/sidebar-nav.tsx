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
      {/* Brand & Section Navigation */}
      <div className="space-y-6">
        {/* Brand Header */}
        <div className="flex items-center justify-between pb-2 border-b border-sidebar-border/60">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary text-primary-foreground shadow-sm shadow-primary/20 ring-1 ring-primary/40">
              <Code2 className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-1.5">
                <span className="font-semibold tracking-tight text-sm text-foreground">
                  CodeAtlas
                </span>
                <span className="rounded bg-primary/10 text-primary dark:bg-primary/20 px-1.5 py-0.2 text-[10px] font-mono font-medium">
                  v1.0
                </span>
              </div>
              <p className="text-[11px] text-muted-foreground">
                Code Intelligence Platform
              </p>
            </div>
          </div>

          {/* Close button for mobile drawer */}
          <div className="md:hidden">
            <Button
              variant="ghost"
              size="icon-xs"
              onClick={onCloseMobile}
              aria-label="Close navigation sidebar"
            >
              <X className="h-4 w-4" />
            </Button>
          </div>
        </div>

        {/* Active Repository Widget in Sidebar */}
        <div className="rounded-lg border border-border bg-card/60 p-3 shadow-xs">
          <div className="flex items-center justify-between mb-1.5">
            <span className="text-[10px] font-mono uppercase tracking-wider text-muted-foreground flex items-center gap-1">
              <Layers className="h-3 w-3 text-primary" />
              Active Workspace
            </span>
            {activeRepository && (
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500 animate-pulse" />
            )}
          </div>

          {activeRepository ? (
            <div className="space-y-1">
              <p className="text-xs font-semibold text-foreground truncate">
                {activeRepository.name}
              </p>
              <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
                <span className="truncate max-w-[110px] font-mono">
                  {activeRepository.branch}
                </span>
                <span>&bull;</span>
                <Badge
                  variant="secondary"
                  className="font-mono text-[9px] h-3.5 px-1 font-normal"
                >
                  {activeRepository.file_count} files
                </Badge>
              </div>
            </div>
          ) : (
            <div className="text-[11px] text-muted-foreground italic">
              No repository selected.
              <button
                type="button"
                onClick={() => {
                  onSelectSection("repositories");
                  onCloseMobile();
                }}
                className="block text-primary hover:underline font-normal not-italic mt-0.5"
              >
                Ingest repository &rarr;
              </button>
            </div>
          )}
        </div>

        {/* Navigation Items List */}
        <div className="space-y-1">
          <span className="text-[10px] font-mono uppercase tracking-wider text-muted-foreground px-2 block mb-2">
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
                  className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-medium transition-all text-left group ${
                    isActive
                      ? "bg-primary text-primary-foreground shadow-sm shadow-primary/20 font-semibold"
                      : "text-muted-foreground hover:text-foreground hover:bg-muted/70"
                  }`}
                  aria-current={isActive ? "page" : undefined}
                >
                  <Icon
                    className={`h-4 w-4 shrink-0 transition-colors ${
                      isActive
                        ? "text-primary-foreground"
                        : "text-muted-foreground group-hover:text-primary"
                    }`}
                  />
                  <div className="flex-1 truncate">
                    <span className="block truncate">{item.title}</span>
                    <span
                      className={`block text-[10px] truncate ${
                        isActive
                          ? "text-primary-foreground/80 font-normal"
                          : "text-muted-foreground/80 font-normal"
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
        <div className="flex items-center justify-between text-[11px] text-muted-foreground">
          <span className="flex items-center gap-1.5 font-mono">
            <Sparkles className="h-3 w-3 text-primary" />
            CodeAtlas Intelligence
          </span>
          <span className="font-mono text-[10px]">Dev</span>
        </div>
        <p className="text-[10px] text-muted-foreground/80 leading-relaxed">
          Hybrid dense vector search, code graphs, &amp; validated LLM reasoning.
        </p>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop Persistent Left Sidebar */}
      <aside className="hidden md:flex md:w-64 md:shrink-0 md:flex-col fixed inset-y-0 left-0 z-30">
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
