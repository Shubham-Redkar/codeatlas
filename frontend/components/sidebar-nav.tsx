"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ChevronLeft,
  ChevronRight,
  Code2,
  FileCode2,
  FolderGit2,
  GitFork,
  Layers,
  LogIn,
  LogOut,
  Search,
  Settings,
  Sparkles,
  X,
} from "lucide-react";

import { useAuth } from "@/lib/auth-context";
import {
  SETTINGS_NAV_ITEM,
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
  Settings,
};

interface SidebarNavProps {
  activeSection: WorkspaceSection;
  onSelectSection: (section: WorkspaceSection) => void;
  activeRepository: RepositoryResponse | null;
  isOpenMobile: boolean;
  onCloseMobile: () => void;
  isCollapsed?: boolean;
  onToggleCollapse?: () => void;
}

export function SidebarNav({
  activeSection,
  onSelectSection,
  activeRepository,
  isOpenMobile,
  onCloseMobile,
  isCollapsed = false,
  onToggleCollapse,
}: SidebarNavProps) {
  const router = useRouter();
  const { user, logout, isAuthenticated } = useAuth();

  const handleLogout = React.useCallback(async () => {
    await logout();
    router.push("/login");
  }, [logout, router]);

  // Dismiss mobile drawer on Escape key press
  React.useEffect(() => {
    if (!isOpenMobile) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onCloseMobile();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpenMobile, onCloseMobile]);

  // Lock body scroll while mobile drawer is open
  React.useEffect(() => {
    if (isOpenMobile) {
      const originalOverflow = document.body.style.overflow;
      document.body.style.overflow = "hidden";
      return () => {
        document.body.style.overflow = originalOverflow;
      };
    }
  }, [isOpenMobile]);

  // Collapsed Sidebar View (Tablet / Compact Desktop: 72px width)
  const navCollapsedContent = (
    <div className="flex h-full flex-col justify-between py-4 px-2.5 bg-sidebar text-sidebar-foreground border-r border-sidebar-border items-center">
      <div className="flex flex-col items-center gap-5 w-full">
        {/* Brand Icon */}
        <div
          className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-sm shadow-primary/20 ring-1 ring-primary/40 cursor-pointer"
          title="CodeAtlas Platform v1.0"
          onClick={onToggleCollapse}
        >
          <Code2 className="h-5 w-5" />
        </div>

        {/* Expand Sidebar Toggle Button */}
        {onToggleCollapse && (
          <Button
            variant="ghost"
            size="icon-sm"
            onClick={onToggleCollapse}
            aria-label="Expand sidebar navigation"
            title="Expand sidebar navigation"
            className="text-muted-foreground hover:text-foreground"
          >
            <ChevronRight className="h-4 w-4" />
          </Button>
        )}

        {/* Compact Active Repository Indicator */}
        <div
          className="w-10 h-10 rounded-lg border border-border bg-card/60 flex items-center justify-center relative cursor-pointer group"
          title={
            activeRepository
              ? `Active Workspace: ${activeRepository.name} (${activeRepository.branch})`
              : "No repository selected (click to ingest)"
          }
          onClick={() => {
            onSelectSection("repositories");
          }}
        >
          <Layers className="h-4 w-4 text-primary" />
          {activeRepository && (
            <span className="absolute top-1 right-1 h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />
          )}
        </div>

        {/* Icon-Only Nav Items */}
        <nav
          className="flex flex-col items-center gap-2 w-full pt-2 border-t border-sidebar-border/60"
          aria-label="Main Navigation"
        >
          {WORKSPACE_NAV_CONFIG.map((item) => {
            const Icon = ICON_MAP[item.iconName];
            const isActive = activeSection === item.id;

            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelectSection(item.id)}
                title={`${item.title} — ${item.description}`}
                aria-label={item.title}
                aria-current={isActive ? "page" : undefined}
                className={`w-10 h-10 rounded-lg flex items-center justify-center transition-all duration-150 cursor-pointer ${
                  isActive
                    ? "bg-primary text-primary-foreground shadow-subtle"
                    : "text-muted-foreground hover:text-foreground hover:bg-muted/70 hover:shadow-2xs active:translate-y-px"
                }`}
              >
                <Icon className="h-4.5 w-4.5" />
              </button>
            );
          })}
        </nav>
      </div>

      {/* Collapsed Footer Profile & Auth Actions */}
      <div className="pt-3 border-t border-sidebar-border/60 flex flex-col items-center gap-2">
        {isAuthenticated && user ? (
          <>
            <button
              type="button"
              onClick={() => onSelectSection("settings")}
              title={`${SETTINGS_NAV_ITEM.title} — ${user.display_name}`}
              aria-label="Account Settings"
              aria-current={activeSection === "settings" ? "page" : undefined}
              className={`h-8 w-8 rounded-full flex items-center justify-center font-bold text-xs shrink-0 cursor-pointer transition-all ${
                activeSection === "settings"
                  ? "bg-primary text-primary-foreground ring-2 ring-primary/40"
                  : "bg-primary/20 text-primary hover:bg-primary/30"
              }`}
            >
              {user.display_name.charAt(0).toUpperCase()}
            </button>
            <Button
              variant="ghost"
              size="icon-sm"
              onClick={() => onSelectSection("settings")}
              title="Account Settings"
              aria-label="Account Settings"
              className={
                activeSection === "settings"
                  ? "text-primary bg-primary/10"
                  : "text-muted-foreground hover:text-foreground"
              }
            >
              <Settings className="h-4 w-4" />
            </Button>
            <Button
              variant="ghost"
              size="icon-sm"
              onClick={handleLogout}
              title="Sign out"
              aria-label="Sign out"
              className="text-muted-foreground hover:text-destructive"
            >
              <LogOut className="h-4 w-4" />
            </Button>
          </>
        ) : (
          <Link
            href="/login"
            className="h-8 w-8 rounded-lg flex items-center justify-center text-muted-foreground hover:text-primary hover:bg-muted/70 transition-colors"
            title="Sign in to account"
          >
            <LogIn className="h-4 w-4" />
          </Link>
        )}
      </div>
    </div>
  );

  // Expanded Sidebar View (Desktop / Mobile Drawer: 288px width)
  const navExpandedContent = (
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

          <div className="flex items-center gap-1">
            {/* Collapse toggle button for tablet/desktop */}
            {onToggleCollapse && (
              <Button
                variant="ghost"
                size="icon-sm"
                onClick={onToggleCollapse}
                aria-label="Collapse sidebar navigation"
                title="Collapse sidebar navigation"
                className="hidden md:inline-flex text-muted-foreground hover:text-foreground"
              >
                <ChevronLeft className="h-4 w-4" />
              </Button>
            )}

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

      {/* Sidebar Footer: User Profile & Engine Status */}
      <div className="pt-3 border-t border-sidebar-border/60 space-y-3">
        {/* User Authentication Profile Widget */}
        <div>
          {isAuthenticated && user ? (
            <div className="space-y-2">
              <div
                className={`rounded-xl border p-2.5 flex items-center justify-between shadow-subtle transition-colors ${
                  activeSection === "settings"
                    ? "border-primary/40 bg-primary/5"
                    : "border-border bg-card/60"
                }`}
              >
                <button
                  type="button"
                  onClick={() => {
                    onSelectSection("settings");
                    onCloseMobile();
                  }}
                  className="flex items-center gap-2.5 overflow-hidden text-left flex-1 min-w-0 cursor-pointer group"
                  aria-label="Open account settings"
                >
                  <div className="h-8 w-8 rounded-full bg-primary/20 text-primary flex items-center justify-center font-bold text-xs shrink-0 ring-1 ring-primary/30">
                    {user.display_name.charAt(0).toUpperCase()}
                  </div>
                  <div className="overflow-hidden min-w-0">
                    <p className="text-xs font-semibold text-foreground truncate group-hover:text-primary transition-colors">
                      {user.display_name}
                    </p>
                    <p className="text-[11px] text-muted-foreground truncate">
                      {user.email}
                    </p>
                  </div>
                </button>
                <div className="flex items-center gap-0.5 shrink-0">
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    onClick={() => {
                      onSelectSection("settings");
                      onCloseMobile();
                    }}
                    title="Account Settings"
                    aria-label="Account Settings"
                    aria-current={activeSection === "settings" ? "page" : undefined}
                    className={`cursor-pointer ${
                      activeSection === "settings"
                        ? "text-primary bg-primary/10"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    <Settings className="h-4 w-4" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    onClick={handleLogout}
                    title="Sign out"
                    aria-label="Sign out"
                    className="text-muted-foreground hover:text-destructive shrink-0 cursor-pointer"
                  >
                    <LogOut className="h-4 w-4" />
                  </Button>
                </div>
              </div>
            </div>
          ) : (
            <Link
              href="/login"
              className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-lg bg-primary text-primary-foreground hover:bg-primary/90 text-xs font-semibold shadow-subtle transition-all cursor-pointer"
            >
              <LogIn className="h-3.5 w-3.5" />
              <span>Sign in to account</span>
            </Link>
          )}
        </div>

        <div className="flex items-center justify-between text-xs text-muted-foreground">
          <span className="flex items-center gap-1.5 font-medium">
            <Sparkles className="h-3.5 w-3.5 text-primary" />
            CodeAtlas Platform
          </span>
          <span className="font-mono text-xs text-muted-foreground/80">v1.0</span>
        </div>
        <p className="text-xs text-muted-foreground/80 leading-relaxed">
          Vector search, dependency graphs, &amp; validated LLM reasoning.
        </p>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop / Tablet Persistent Left Sidebar */}
      <aside
        className={`hidden md:flex md:shrink-0 md:flex-col fixed inset-y-0 left-0 z-30 transition-all duration-200 ${
          isCollapsed ? "md:w-[72px]" : "md:w-72"
        }`}
      >
        {isCollapsed ? navCollapsedContent : navExpandedContent}
      </aside>

      {/* Mobile Backdrop & Drawer */}
      {isOpenMobile && (
        <div className="md:hidden fixed inset-0 z-50 flex" role="dialog" aria-modal="true">
          {/* Backdrop */}
          <div
            className="fixed inset-0 bg-background/80 backdrop-blur-xs transition-opacity animate-in fade-in duration-200"
            onClick={onCloseMobile}
            aria-hidden="true"
          />

          {/* Drawer Content */}
          <div className="relative flex w-full max-w-xs flex-1 flex-col shadow-xl z-50 animate-in slide-in-from-left duration-200">
            {navExpandedContent}
          </div>
        </div>
      )}
    </>
  );
}
