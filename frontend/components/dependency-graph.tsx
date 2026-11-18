"use client";

import * as React from "react";
import { createPortal } from "react-dom";
import {
  ReactFlow,
  Controls,
  Background,
  BackgroundVariant,
  MiniMap,
  Panel,
  MarkerType,
  type Node,
  type Edge,
  type NodeMouseHandler,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";

import {
  AlertCircle,
  Check,
  ChevronDown,
  ChevronUp,
  FileCode2,
  FolderGit2,
  GitBranch,
  GitFork,
  Info,
  Loader2,
  Map,
  RotateCcw,
  Search,
  Sparkles,
  X,
} from "lucide-react";

import { getFileDependencies, getRepositoryFiles } from "@/lib/api";
import { ApiClientError } from "@/lib/api/client";
import {
  computeDropdownPosition,
  type DropdownPositionResult,
} from "@/lib/dropdown-position";
import {
  getMiniMapNodeColor,
  getMiniMapThemeColors,
  getResponsiveMiniMapDimensions,
  MINIMAP_DESKTOP_DIMS,
} from "@/lib/minimap-config";
import {
  mapFileDependenciesToGraph,
  type GraphNodeData,
} from "@/lib/graph-mapping";
import type {
  FileDependencyResponse,
  RepositoryFileItem,
  RepositoryResponse,
} from "@/lib/types";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useTheme } from "./theme-provider";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";

export interface DependencyGraphProps {
  activeRepository: RepositoryResponse | null;
  onNavigateToRepositories: () => void;
  onNavigateToReasoning: () => void;
}

const emptySubscribe = () => () => {};
const useIsomorphicLayoutEffect =
  typeof window !== "undefined" ? React.useLayoutEffect : React.useEffect;

function useIsMounted() {
  return React.useSyncExternalStore(
    emptySubscribe,
    () => true,
    () => false
  );
}

function useMiniMapDimensions() {
  const subscribe = React.useCallback((callback: () => void) => {
    window.addEventListener("resize", callback);
    return () => window.removeEventListener("resize", callback);
  }, []);

  return React.useSyncExternalStore(
    subscribe,
    () => getResponsiveMiniMapDimensions(window.innerWidth),
    () => MINIMAP_DESKTOP_DIMS
  );
}

export function DependencyGraph({
  activeRepository,
  onNavigateToRepositories,
  onNavigateToReasoning,
}: DependencyGraphProps) {
  const { theme } = useTheme();
  const isDark = theme === "dark";
  const mounted = useIsMounted();
  const [showMiniMap, setShowMiniMap] = React.useState(true);
  const miniMapDimensions = useMiniMapDimensions();
  const miniMapTheme = React.useMemo(() => getMiniMapThemeColors(isDark), [isDark]);

  const [repositoryFiles, setRepositoryFiles] = React.useState<RepositoryFileItem[]>([]);
  const [isLoadingFiles, setIsLoadingFiles] = React.useState(false);
  const [filesLoadError, setFilesLoadError] = React.useState<string | null>(null);

  const [selectedFile, setSelectedFile] = React.useState<RepositoryFileItem | null>(null);
  const [fileSearchQuery, setFileSearchQuery] = React.useState("");
  const [isDropdownOpen, setIsDropdownOpen] = React.useState(false);
  const [highlightedIndex, setHighlightedIndex] = React.useState(0);

  const triggerButtonRef = React.useRef<HTMLButtonElement | null>(null);
  const popoverRef = React.useRef<HTMLDivElement | null>(null);
  const searchInputRef = React.useRef<HTMLInputElement | null>(null);
  const itemRefs = React.useRef<(HTMLButtonElement | null)[]>([]);

  const [dropdownPosition, setDropdownPosition] =
    React.useState<DropdownPositionResult | null>(null);

  const [fileIdInput, setFileIdInput] = React.useState("");
  const [includeTransitive, setIncludeTransitive] = React.useState(false);
  const [showManualInput, setShowManualInput] = React.useState(false);

  const [isLoading, setIsLoading] = React.useState(false);
  const [apiError, setApiError] = React.useState<string | null>(null);
  const [activeFileDetails, setActiveFileDetails] =
    React.useState<FileDependencyResponse | null>(null);

  const [selectedNodeData, setSelectedNodeData] =
    React.useState<GraphNodeData | null>(null);

  const calculatePosition = React.useCallback((): DropdownPositionResult | null => {
    if (!triggerButtonRef.current) return null;
    const rect = triggerButtonRef.current.getBoundingClientRect();
    return computeDropdownPosition({
      triggerRect: rect,
      viewportWidth: window.innerWidth,
      viewportHeight: window.innerHeight,
    });
  }, []);

  const updateDropdownPosition = React.useCallback(() => {
    const pos = calculatePosition();
    if (pos) {
      setDropdownPosition(pos);
    }
  }, [calculatePosition]);

  const handleToggleDropdown = React.useCallback(() => {
    if (isDropdownOpen) {
      setIsDropdownOpen(false);
      return;
    }
    const pos = calculatePosition();
    if (pos) {
      setDropdownPosition(pos);
    }
    setHighlightedIndex(0);
    setIsDropdownOpen(true);
  }, [isDropdownOpen, calculatePosition]);

  // Recalculate dropdown position on window resize or scroll prior to paint
  useIsomorphicLayoutEffect(() => {
    if (!isDropdownOpen) return;
    updateDropdownPosition();

    const handleWindowChange = () => {
      updateDropdownPosition();
    };

    window.addEventListener("resize", handleWindowChange);
    window.addEventListener("scroll", handleWindowChange, true);
    return () => {
      window.removeEventListener("resize", handleWindowChange);
      window.removeEventListener("scroll", handleWindowChange, true);
    };
  }, [isDropdownOpen, updateDropdownPosition]);

  // Focus search input when dropdown opens
  React.useEffect(() => {
    if (isDropdownOpen) {
      const timer = setTimeout(() => {
        setHighlightedIndex(0);
        searchInputRef.current?.focus();
      }, 30);
      return () => clearTimeout(timer);
    }
  }, [isDropdownOpen]);

  // Scroll highlighted item into view
  React.useEffect(() => {
    if (isDropdownOpen && itemRefs.current[highlightedIndex]) {
      itemRefs.current[highlightedIndex]?.scrollIntoView({
        block: "nearest",
      });
    }
  }, [highlightedIndex, isDropdownOpen]);

  // Close file selector dropdown when clicking outside
  React.useEffect(() => {
    if (!isDropdownOpen) return;
    const handleOutsideClick = (event: MouseEvent) => {
      const target = event.target as Element | null;
      if (!target) return;
      if (
        triggerButtonRef.current?.contains(target) ||
        popoverRef.current?.contains(target)
      ) {
        return;
      }
      setIsDropdownOpen(false);
    };

    // Small delay ensures opening click event does not trigger immediate dismissal
    const timer = setTimeout(() => {
      document.addEventListener("mousedown", handleOutsideClick);
    }, 10);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("mousedown", handleOutsideClick);
    };
  }, [isDropdownOpen]);

  // Fetch repository files when activeRepository changes
  React.useEffect(() => {
    let isSubscribed = true;
    const repoId = activeRepository?.id;

    if (!repoId) {
      queueMicrotask(() => {
        if (!isSubscribed) return;
        setRepositoryFiles([]);
        setSelectedFile(null);
        setActiveFileDetails(null);
      });
      return () => {
        isSubscribed = false;
      };
    }

    queueMicrotask(() => {
      if (!isSubscribed) return;
      setIsLoadingFiles(true);
      setFilesLoadError(null);
    });

    getRepositoryFiles(repoId)
      .then((data) => {
        if (!isSubscribed) return;
        setRepositoryFiles(data);
      })
      .catch((err: unknown) => {
        if (!isSubscribed) return;
        setFilesLoadError(
          err instanceof Error ? err.message : "Failed to load repository files."
        );
      })
      .finally(() => {
        if (isSubscribed) setIsLoadingFiles(false);
      });

    return () => {
      isSubscribed = false;
    };
  }, [activeRepository?.id]);

  const filteredFiles = React.useMemo(() => {
    if (!fileSearchQuery.trim()) return repositoryFiles;
    const q = fileSearchQuery.toLowerCase();
    return repositoryFiles.filter(
      (f) => f.path.toLowerCase().includes(q) || f.id.toLowerCase().includes(q)
    );
  }, [repositoryFiles, fileSearchQuery]);

  // Derive React Flow nodes and edges purely from activeFileDetails, includeTransitive, and theme
  const { nodes, edges } = React.useMemo(() => {
    if (!activeFileDetails) {
      return { nodes: [], edges: [] };
    }

    const { nodes: mappedNodes, edges: mappedEdges } =
      mapFileDependenciesToGraph(activeFileDetails, { includeTransitive });

    const formattedNodes: Node[] = mappedNodes.map((n) => {
      const isFocal = n.data.role === "focal";
      const isDep = n.data.role === "dependency";

      let nodeBg = "bg-card border-border text-foreground";
      if (isFocal) {
        nodeBg = isDark
          ? "bg-primary/20 border-primary text-foreground ring-2 ring-primary/40 font-semibold"
          : "bg-blue-50 border-primary text-foreground ring-2 ring-primary/30 font-semibold shadow-sm";
      } else if (isDep) {
        nodeBg = isDark
          ? "bg-sky-500/10 border-sky-500/40 text-foreground"
          : "bg-sky-50/90 border-sky-300 text-foreground shadow-sm";
      } else {
        nodeBg = isDark
          ? "bg-purple-500/10 border-purple-500/40 text-foreground"
          : "bg-purple-50/90 border-purple-300 text-foreground shadow-sm";
      }

      return {
        id: n.id,
        position: n.position,
        data: {
          label: (
            <div className="flex flex-col gap-0.5 text-left">
              <span className="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">
                {isFocal ? "Focal File" : isDep ? "Imports" : "Imported By"}
              </span>
              <span className="font-mono text-xs font-medium truncate max-w-[200px]">
                {n.data.label}
              </span>
            </div>
          ),
          raw: n.data,
        },
        className: `rounded-lg border px-3 py-2 text-xs shadow-sm transition-all ${nodeBg}`,
      };
    });

    const edgeStroke = isDark ? "#64748b" : "#94a3b8";
    const labelFill = isDark ? "#94a3b8" : "#475569";

    const formattedEdges: Edge[] = mappedEdges.map((e) => ({
      id: e.id,
      source: e.source,
      target: e.target,
      label: e.label,
      animated: e.animated,
      style: {
        stroke: edgeStroke,
        strokeWidth: 1.5,
        ...e.style,
      },
      markerEnd: {
        type: MarkerType.ArrowClosed,
        color: edgeStroke,
      },
      labelStyle: {
        fill: labelFill,
        fontSize: 10,
        fontFamily: "monospace",
      },
    }));

    return { nodes: formattedNodes, edges: formattedEdges };
  }, [activeFileDetails, includeTransitive, isDark]);

  const handleFetchFileDependencies = async (
    e?: React.FormEvent,
    overrideId?: string
  ) => {
    if (e) e.preventDefault();

    const targetId = overrideId !== undefined ? overrideId : fileIdInput;
    const trimmed = targetId.trim();
    if (!trimmed) {
      setApiError("Please select an indexed repository file to inspect its dependency graph.");
      return;
    }

    // Explicit UUID validation: Never send repository UUID to file dependencies endpoint!
    if (
      activeRepository &&
      trimmed.toLowerCase() === activeRepository.id.toLowerCase()
    ) {
      setApiError(
        `"${trimmed}" is the Repository UUID, not an individual File UUID. Please select an indexed file from the dropdown or enter an individual File UUID.`
      );
      return;
    }

    setApiError(null);
    setIsLoading(true);
    setSelectedNodeData(null);

    try {
      const result = await getFileDependencies(trimmed);
      setActiveFileDetails(result);

      // Match selected file in loaded repository files list
      const matched = repositoryFiles.find(
        (f) =>
          f.id.toLowerCase() === trimmed.toLowerCase() ||
          f.path === result.path
      );
      if (matched) {
        setSelectedFile(matched);
      }
    } catch (err: unknown) {
      if (err instanceof ApiClientError) {
        setApiError(
          err.status === 404
            ? `Repository file "${trimmed}" not found in the database. Please select an indexed repository file.`
            : err.message
        );
      } else if (err instanceof Error) {
        setApiError(err.message);
      } else {
        setApiError("Failed to fetch file dependencies.");
      }
      setActiveFileDetails(null);
    } finally {
      setIsLoading(false);
    }
  };

  const handleSelectFile = (file: RepositoryFileItem) => {
    setSelectedFile(file);
    setFileIdInput(file.id);
    setIsDropdownOpen(false);
    setFileSearchQuery("");
    setHighlightedIndex(0);
    handleFetchFileDependencies(undefined, file.id);
  };

  const handleDropdownKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Escape") {
      e.preventDefault();
      setIsDropdownOpen(false);
      triggerButtonRef.current?.focus();
      return;
    }

    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (filteredFiles.length === 0) return;
      setHighlightedIndex((prev) => (prev + 1) % filteredFiles.length);
      return;
    }

    if (e.key === "ArrowUp") {
      e.preventDefault();
      if (filteredFiles.length === 0) return;
      setHighlightedIndex(
        (prev) => (prev - 1 + filteredFiles.length) % filteredFiles.length
      );
      return;
    }

    if (e.key === "Enter") {
      e.preventDefault();
      if (filteredFiles.length > 0 && filteredFiles[highlightedIndex]) {
        handleSelectFile(filteredFiles[highlightedIndex]);
      }
      return;
    }

    if (e.key === "Home" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      setHighlightedIndex(0);
      return;
    }

    if (e.key === "End" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      setHighlightedIndex(filteredFiles.length - 1);
      return;
    }
  };

  const handleNodeClick: NodeMouseHandler = (_, node) => {
    const rawData = (node.data as { raw?: GraphNodeData })?.raw;
    if (rawData) {
      setSelectedNodeData(rawData);
    }
  };

  // If no repository is active, show generous, prominent empty state
  if (!activeRepository) {
    return (
      <div className="w-full max-w-3xl mx-auto my-8 md:my-14 p-8 md:p-12 text-center rounded-2xl border border-border bg-card/60 shadow-card hover:shadow-hover hover:border-border/80 transition-all duration-200 space-y-6">
        <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-primary/10 text-primary mx-auto ring-1 ring-primary/20">
          <GitFork className="h-8 w-8" />
        </div>

        <div className="space-y-2 max-w-lg mx-auto">
          <h2 className="text-2xl md:text-3xl font-bold tracking-tight text-foreground">
            Explore your code dependencies
          </h2>
          <p className="text-sm md:text-base text-muted-foreground leading-relaxed">
            Import a repository to start investigating available file-level dependency relationships.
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
              Direct Import Graphs
            </span>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Visualize immediate module dependencies and incoming dependents.
            </p>
          </div>
          <div className="rounded-xl border border-border/80 bg-muted/20 p-3.5 space-y-1 shadow-2xs hover:shadow-subtle hover:border-border transition-all duration-150">
            <span className="text-xs font-semibold text-foreground block">
              Transitive Resolution
            </span>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Toggle deep multi-hop dependency chains across codebase boundaries.
            </p>
          </div>
          <div className="rounded-xl border border-border/80 bg-muted/20 p-3.5 space-y-1 shadow-2xs hover:shadow-subtle hover:border-border transition-all duration-150">
            <span className="text-xs font-semibold text-foreground block">
              Interactive Inspector
            </span>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Click any node in React Flow to examine its relationship metadata.
            </p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6 w-full">
      {/* Header & Repository Context */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-4">
        <div className="space-y-1">
          <h2 className="text-2xl md:text-3xl font-bold tracking-tight text-foreground flex items-center gap-2.5">
            <GitFork className="h-6 w-6 text-primary" />
            Dependency Graph Studio
          </h2>
          <p className="text-sm md:text-base text-muted-foreground leading-relaxed">
            Interactive React Flow topology of repository import relationships.
          </p>
        </div>

        {/* Real repository context */}
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-2 rounded-lg border border-border bg-card px-3.5 py-1.5 text-sm shadow-xs">
            <FolderGit2 className="h-4 w-4 text-primary" />
            <span className="font-semibold text-foreground">{activeRepository.name}</span>
            <span className="text-muted-foreground flex items-center gap-1">
              <GitBranch className="h-3.5 w-3.5" />
              {activeRepository.branch}
            </span>
            <Badge variant="secondary" className="font-mono text-xs h-4.5 px-2 ml-1">
              {activeRepository.file_count} indexed files
            </Badge>
          </div>
        </div>
      </div>

      {/* Architectural Boundary Notice */}
      <div
        className="rounded-xl border border-border bg-muted/40 p-5 space-y-2.5 shadow-subtle hover:border-border/80 transition-all duration-200"
        role="region"
        aria-label="Repository-wide dependency graph boundary notice"
      >
        <div className="flex items-center gap-2 font-medium text-foreground">
          <Info className="h-4.5 w-4.5 text-primary shrink-0" />
          <span className="text-sm md:text-base font-semibold">
            Architecture Notice: Dependency Graph Scope
          </span>
        </div>
        <p className="text-muted-foreground leading-relaxed pl-6 text-xs md:text-sm">
          The current CodeAtlas backend provides verified file-level dependency analysis through{" "}
          <code className="text-xs font-mono bg-background px-1.5 py-0.5 rounded border border-border">
            GET /api/v1/repositories/files/{`{file_id}`}/dependencies
          </code>
          , but does not expose a repository-wide graph aggregation endpoint. You can inspect any indexed file UUID below to visualize its direct and transitive import relationships.
        </p>
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pl-6 pt-1">
          <span className="text-xs md:text-sm text-muted-foreground">
            Cross-file symbol impact and citation metadata are also available in Hybrid Reasoning.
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

      {/* File Dependency Inspection Bar */}
      <Card className="overflow-visible shadow-card hover:shadow-hover hover:border-border/80 transition-all duration-200">
        <CardContent className="pt-4 pb-4 space-y-3.5">
          <form
            onSubmit={(e) => handleFetchFileDependencies(e)}
            className="flex flex-col gap-3"
          >
            <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
              {/* Left: File Selector / Search Dropdown */}
              <div className="flex-1 flex flex-col sm:flex-row sm:items-center gap-2.5">
                <label
                  htmlFor="file-select-btn"
                  className="text-sm font-medium text-foreground whitespace-nowrap flex items-center gap-1.5"
                >
                  <FileCode2 className="h-4 w-4 text-primary" />
                  Select File:
                </label>

                {/* Dropdown Container */}
                <div className="relative flex-1 sm:max-w-md">
                  <button
                    type="button"
                    id="file-select-btn"
                    ref={triggerButtonRef}
                    onClick={handleToggleDropdown}
                    onKeyDown={(e) => {
                      if (e.key === "ArrowDown" || e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        handleToggleDropdown();
                      }
                    }}
                    aria-haspopup="listbox"
                    aria-expanded={isDropdownOpen}
                    disabled={isLoadingFiles || repositoryFiles.length === 0}
                    className="w-full flex items-center justify-between rounded-md border border-border bg-background px-3 py-2 text-sm text-foreground shadow-2xs hover:bg-muted/30 focus:outline-none focus:ring-1 focus:ring-ring disabled:opacity-50"
                  >
                    <span className="truncate font-mono text-xs">
                      {selectedFile ? (
                        selectedFile.path
                      ) : isLoadingFiles ? (
                        "Loading indexed repository files..."
                      ) : repositoryFiles.length > 0 ? (
                        `Choose an indexed file (${repositoryFiles.length} available)...`
                      ) : (
                        "No indexed files available"
                      )}
                    </span>
                    <ChevronDown
                      className={`h-4 w-4 shrink-0 text-muted-foreground ml-2 transition-transform duration-150 ${
                        isDropdownOpen ? "rotate-180" : ""
                      }`}
                    />
                  </button>

                  {/* Dropdown Popover Rendered via Portal */}
                  {mounted &&
                    isDropdownOpen &&
                    dropdownPosition &&
                    createPortal(
                      <div
                        ref={popoverRef}
                        role="listbox"
                        aria-label="Indexed repository files"
                        style={{
                          position: "fixed",
                          top: `${dropdownPosition.top}px`,
                          left: `${dropdownPosition.left}px`,
                          width: `${dropdownPosition.width}px`,
                          maxHeight: `${dropdownPosition.maxHeight}px`,
                          zIndex: 9999,
                        }}
                        className="rounded-lg border border-border bg-card text-card-foreground shadow-2xl flex flex-col overflow-hidden"
                        onKeyDown={handleDropdownKeyDown}
                      >
                        {/* Pinned Search Input Header */}
                        <div className="p-2 border-b border-border/60 shrink-0 bg-card space-y-1.5">
                          <div className="relative flex items-center">
                            <Search className="h-3.5 w-3.5 text-muted-foreground absolute left-2.5 pointer-events-none" />
                            <Input
                              ref={searchInputRef}
                              placeholder="Filter files (e.g. auth, alert, .py)..."
                              value={fileSearchQuery}
                              onChange={(e) => {
                                setFileSearchQuery(e.target.value);
                                setHighlightedIndex(0);
                              }}
                              className="h-8 pl-8 pr-7 text-xs font-mono"
                            />
                            {fileSearchQuery && (
                              <button
                                type="button"
                                onClick={() => {
                                  setFileSearchQuery("");
                                  setHighlightedIndex(0);
                                  searchInputRef.current?.focus();
                                }}
                                className="absolute right-2 p-0.5 text-muted-foreground hover:text-foreground rounded"
                                aria-label="Clear filter"
                              >
                                <X className="h-3 w-3" />
                              </button>
                            )}
                          </div>

                          <div className="flex items-center justify-between px-1 text-[11px] text-muted-foreground font-mono">
                            <span>
                              {filteredFiles.length === repositoryFiles.length
                                ? `${repositoryFiles.length} files`
                                : `${filteredFiles.length} of ${repositoryFiles.length} files`}
                            </span>
                            <span className="text-[10px] hidden sm:inline text-muted-foreground/80">
                              ↑↓ navigate • ↵ select • Esc close
                            </span>
                          </div>
                        </div>

                        {/* Scrollable File List */}
                        <div
                          className="overflow-y-auto flex-1 min-h-0 p-1 divide-y divide-border/30 text-xs"
                        >
                          {filteredFiles.length > 0 ? (
                            filteredFiles.map((file, idx) => {
                              const isSelected = selectedFile?.id === file.id;
                              const isHighlighted = idx === highlightedIndex;
                              return (
                                <button
                                  key={file.id}
                                  ref={(el) => {
                                    itemRefs.current[idx] = el;
                                  }}
                                  type="button"
                                  role="option"
                                  aria-selected={isSelected}
                                  onClick={() => handleSelectFile(file)}
                                  onMouseEnter={() => setHighlightedIndex(idx)}
                                  className={`w-full text-left px-2.5 py-1.5 rounded flex items-center justify-between gap-2 transition-colors ${
                                    isSelected
                                      ? "bg-primary/15 text-primary font-medium"
                                      : isHighlighted
                                      ? "bg-muted text-foreground"
                                      : "text-foreground hover:bg-muted/60"
                                  }`}
                                >
                                  <span className="font-mono text-xs truncate flex-1">
                                    {file.path}
                                  </span>
                                  <div className="flex items-center gap-1.5 shrink-0">
                                    {file.language && (
                                      <Badge
                                        variant="outline"
                                        className="text-[10px] h-4 font-mono uppercase px-1"
                                      >
                                        {file.language}
                                      </Badge>
                                    )}
                                    {isSelected && (
                                      <Check className="h-3.5 w-3.5 text-primary shrink-0" />
                                    )}
                                  </div>
                                </button>
                              );
                            })
                          ) : (
                            <div className="py-6 text-center text-xs text-muted-foreground space-y-1">
                              <p>No files match &quot;{fileSearchQuery}&quot;</p>
                              <button
                                type="button"
                                onClick={() => {
                                  setFileSearchQuery("");
                                  setHighlightedIndex(0);
                                  searchInputRef.current?.focus();
                                }}
                                className="text-primary hover:underline text-[11px]"
                              >
                                Clear filter
                              </button>
                            </div>
                          )}
                        </div>
                      </div>,
                      document.body
                    )}
                </div>
              </div>

              {/* Right: Transitive toggle, Load Button, and Manual UUID toggle */}
              <div className="flex flex-wrap items-center justify-between sm:justify-start gap-3">
                <label className="flex items-center gap-2 text-sm text-muted-foreground cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={includeTransitive}
                    onChange={(e) => setIncludeTransitive(e.target.checked)}
                    className="rounded border-border text-primary focus:ring-primary/40 h-4 w-4"
                  />
                  <span>Include Transitive</span>
                </label>

                <Button
                  type="submit"
                  size="default"
                  disabled={isLoading || (!selectedFile && !fileIdInput.trim())}
                  className="h-9 px-4 text-sm font-medium gap-2 shrink-0"
                >
                  {isLoading ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      Loading Graph...
                    </>
                  ) : (
                    <>
                      <Sparkles className="h-3.5 w-3.5" />
                      Load Graph
                    </>
                  )}
                </Button>

                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setShowManualInput((prev) => !prev)}
                  className="h-8 text-xs text-muted-foreground hover:text-foreground"
                >
                  {showManualInput ? "Hide UUID Input" : "Manual UUID"}
                </Button>
              </div>
            </div>

            {/* Manual UUID Input Mode */}
            {showManualInput && (
              <div className="pt-2 border-t border-border/50 flex flex-col sm:flex-row sm:items-center gap-2">
                <label
                  htmlFor="file-uuid-input"
                  className="text-xs font-medium text-muted-foreground whitespace-nowrap"
                >
                  Inspect File UUID:
                </label>
                <Input
                  id="file-uuid-input"
                  name="fileId"
                  placeholder="Enter individual File UUID (not Repository UUID)"
                  value={fileIdInput}
                  onChange={(e) => {
                    setFileIdInput(e.target.value);
                    if (apiError) setApiError(null);
                  }}
                  disabled={isLoading}
                  className="h-8 text-xs font-mono flex-1 sm:max-w-md"
                />
                <span className="text-[11px] text-muted-foreground">
                  (Repo UUID:{" "}
                  <code className="bg-muted px-1 rounded">
                    {activeRepository.id.slice(0, 8)}...
                  </code>
                  )
                </span>
              </div>
            )}
          </form>

          {/* Active File Context Pill */}
          {selectedFile && (
            <div className="flex flex-wrap items-center gap-2 text-xs pt-1 border-t border-border/40">
              <span className="text-muted-foreground font-medium">Selected File:</span>
              <span className="font-mono text-foreground font-semibold bg-muted/60 px-2 py-0.5 rounded border border-border">
                {selectedFile.path}
              </span>
              <span className="text-muted-foreground">&bull;</span>
              <span className="font-mono text-[11px] text-muted-foreground">
                File UUID: {selectedFile.id}
              </span>
              {selectedFile.language && (
                <Badge
                  variant="secondary"
                  className="font-mono text-[10px] h-4 px-1.5 ml-auto"
                >
                  {selectedFile.language}
                </Badge>
              )}
            </div>
          )}

          {/* Error Message */}
          {apiError && (
            <p className="text-xs text-destructive flex items-center gap-1.5 mt-2" role="alert">
              <AlertCircle className="h-4 w-4 shrink-0" />
              {apiError}
            </p>
          )}

          {filesLoadError && (
            <p className="text-xs text-amber-600 dark:text-amber-400 flex items-center gap-1.5 mt-1">
              <Info className="h-3.5 w-3.5 shrink-0" />
              {filesLoadError}
            </p>
          )}
        </CardContent>
      </Card>

      {/* Main React Flow Graph Canvas */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        {/* React Flow Viewport Container */}
        <div
          className={`lg:col-span-9 relative h-[420px] sm:h-[500px] lg:h-[600px] w-full rounded-lg border border-border overflow-hidden shadow-sm transition-colors ${
            isDark ? "bg-[#0b1120]" : "bg-[#f8fafc]"
          }`}
        >
          {activeFileDetails ? (
            <ReactFlow
              nodes={nodes}
              edges={edges}
              onNodeClick={handleNodeClick}
              fitView
              className={isDark ? "dark" : ""}
            >
              <Background
                variant={BackgroundVariant.Dots}
                gap={16}
                size={1}
                color={isDark ? "#334155" : "#cbd5e1"}
              />
              <Controls className="bg-card border-border text-foreground shadow-sm" />
              <Panel
                position="bottom-right"
                className="!m-3 sm:!m-4 flex flex-col items-end gap-1.5 z-10 pointer-events-auto select-none"
              >
                <button
                  type="button"
                  onClick={() => setShowMiniMap((prev) => !prev)}
                  aria-expanded={showMiniMap}
                  aria-label={showMiniMap ? "Hide MiniMap overview" : "Show MiniMap overview"}
                  title={showMiniMap ? "Collapse MiniMap" : "Expand MiniMap"}
                  className="flex items-center gap-1.5 rounded-lg border border-border/80 bg-card/90 hover:bg-card px-2.5 py-1 text-xs font-medium text-muted-foreground hover:text-foreground shadow-xs backdrop-blur-xs transition-all duration-150 focus:outline-hidden focus:ring-1 focus:ring-ring"
                >
                  <Map className="h-3.5 w-3.5 text-primary shrink-0" />
                  <span className="text-[11px] font-medium">MiniMap</span>
                  {showMiniMap ? (
                    <ChevronDown className="h-3 w-3 opacity-60 transition-transform" />
                  ) : (
                    <ChevronUp className="h-3 w-3 opacity-60 transition-transform" />
                  )}
                </button>

                {showMiniMap && (
                  <MiniMap
                    className="!static !m-0 rounded-xl border border-border/80 shadow-md backdrop-blur-xs overflow-hidden transition-all duration-200"
                    style={{
                      width: miniMapDimensions.width,
                      height: miniMapDimensions.height,
                    }}
                    bgColor={miniMapTheme.bgColor}
                    maskColor={miniMapTheme.maskColor}
                    maskStrokeColor={miniMapTheme.maskStrokeColor}
                    maskStrokeWidth={miniMapTheme.maskStrokeWidth}
                    nodeColor={(node) => {
                      const role = (node.data as { raw?: GraphNodeData })?.raw?.role;
                      return getMiniMapNodeColor(role, isDark);
                    }}
                    nodeStrokeColor={miniMapTheme.nodeStrokeColor}
                    nodeStrokeWidth={miniMapTheme.nodeStrokeWidth}
                    nodeBorderRadius={miniMapTheme.nodeBorderRadius}
                    pannable
                    zoomable
                    ariaLabel="CodeAtlas Dependency Graph Overview"
                  />
                )}
              </Panel>
            </ReactFlow>
          ) : (
            /* Empty State Overlay when no file dependency has been loaded */
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 p-6 text-center">
              <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-muted/40 text-muted-foreground ring-1 ring-border">
                <GitFork className="h-6 w-6 text-primary" />
              </div>
              <h3 className="text-sm md:text-base font-semibold text-foreground">
                Select an Indexed File to Inspect Dependencies
              </h3>
              <p className="max-w-md text-xs sm:text-sm text-muted-foreground leading-relaxed">
                {repositoryFiles.length > 0
                  ? `Select an indexed repository file above to inspect its dependency graph (${repositoryFiles.length} files available in ${activeRepository.name}).`
                  : "Select an indexed repository file to inspect its dependency graph."}
              </p>
              {repositoryFiles.length > 0 && !selectedFile && (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={handleToggleDropdown}
                  className="mt-1 text-xs font-medium gap-1.5"
                >
                  <FileCode2 className="h-3.5 w-3.5 text-primary" />
                  Select File from Repository
                </Button>
              )}
            </div>
          )}
        </div>

        {/* Node Metadata Inspector Sidebar */}
        <div className="lg:col-span-3 space-y-4 w-full">
          <Card className="h-auto min-h-[220px] lg:h-[600px] flex flex-col shadow-card hover:border-border/80 transition-all duration-200">
            <CardHeader className="pb-3 border-b border-border/60">
              <CardTitle className="text-xs font-semibold uppercase tracking-wider flex items-center gap-1.5">
                <FileCode2 className="h-4 w-4 text-primary" />
                Node Inspector
              </CardTitle>
              <CardDescription className="text-[11px]">
                Click any node in the graph to inspect its relationship metadata.
              </CardDescription>
            </CardHeader>

            <CardContent className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
              {selectedNodeData ? (
                <div className="space-y-3">
                  <div className="space-y-1">
                    <span className="text-[10px] uppercase font-mono text-muted-foreground">
                      Node Path
                    </span>
                    <p className="font-mono text-xs font-semibold text-foreground break-all bg-muted/40 p-2 rounded border border-border">
                      {selectedNodeData.path}
                    </p>
                  </div>

                  <div className="space-y-1">
                    <span className="text-[10px] uppercase font-mono text-muted-foreground">
                      Relationship Role
                    </span>
                    <div>
                      <Badge
                        variant={selectedNodeData.role === "focal" ? "default" : "outline"}
                        className="font-mono text-xs uppercase"
                      >
                        {selectedNodeData.role === "focal"
                          ? "Inspected Focal File"
                          : selectedNodeData.role === "dependency"
                          ? "Imported Dependency"
                          : "Imported By Dependent"}
                      </Badge>
                    </div>
                  </div>

                  <div className="space-y-1">
                    <span className="text-[10px] uppercase font-mono text-muted-foreground">
                      Dependency Type
                    </span>
                    <p className="text-xs text-foreground font-medium">
                      {selectedNodeData.isDirect ? "Direct Import" : "Transitive Import"}
                    </p>
                  </div>

                  {selectedNodeData.fileId && (
                    <div className="space-y-1">
                      <span className="text-[10px] uppercase font-mono text-muted-foreground">
                        File UUID
                      </span>
                      <code className="font-mono text-[11px] block bg-background p-1.5 rounded border border-border break-all">
                        {selectedNodeData.fileId}
                      </code>
                    </div>
                  )}

                  <div className="pt-2">
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setSelectedNodeData(null)}
                      className="h-7 text-xs gap-1 text-muted-foreground"
                    >
                      <RotateCcw className="h-3 w-3" />
                      Clear Selection
                    </Button>
                  </div>
                </div>
              ) : activeFileDetails ? (
                <div className="space-y-3">
                  <div className="space-y-1">
                    <span className="text-[10px] uppercase font-mono text-muted-foreground">
                      Active Graph Details
                    </span>
                    <p className="font-mono text-xs font-semibold text-foreground break-all">
                      {activeFileDetails.path}
                    </p>
                  </div>
                  <div className="space-y-1 text-muted-foreground text-[11px]">
                    <div>
                      Direct Dependencies:{" "}
                      <span className="text-foreground font-semibold">
                        {activeFileDetails.dependencies.length}
                      </span>
                    </div>
                    <div>
                      Direct Dependents:{" "}
                      <span className="text-foreground font-semibold">
                        {activeFileDetails.dependents.length}
                      </span>
                    </div>
                    <div>
                      Transitive Dependencies:{" "}
                      <span className="text-foreground font-semibold">
                        {activeFileDetails.transitive_dependencies.length}
                      </span>
                    </div>
                    <div>
                      Transitive Dependents:{" "}
                      <span className="text-foreground font-semibold">
                        {activeFileDetails.transitive_dependents.length}
                      </span>
                    </div>
                  </div>
                  <p className="text-[11px] text-muted-foreground pt-2">
                    Click any node in the canvas to inspect its metadata.
                  </p>
                </div>
              ) : (
                <p className="text-xs text-muted-foreground italic">
                  No node selected. Load a file graph above or click on any rendered node.
                </p>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
