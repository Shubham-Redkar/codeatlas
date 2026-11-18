"use client";

import * as React from "react";
import {
  ReactFlow,
  Controls,
  Background,
  BackgroundVariant,
  MiniMap,
  MarkerType,
  type Node,
  type Edge,
  type NodeMouseHandler,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";

import {
  AlertCircle,
  FileCode2,
  FolderGit2,
  GitBranch,
  GitFork,
  Info,
  Loader2,
  RotateCcw,
  Search,
  Sparkles,
} from "lucide-react";

import { getFileDependencies } from "@/lib/api";
import { ApiClientError } from "@/lib/api/client";
import {
  mapFileDependenciesToGraph,
  type GraphNodeData,
} from "@/lib/graph-mapping";
import type { FileDependencyResponse, RepositoryResponse } from "@/lib/types";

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

export function DependencyGraph({
  activeRepository,
  onNavigateToRepositories,
  onNavigateToReasoning,
}: DependencyGraphProps) {
  const { theme } = useTheme();
  const isDark = theme === "dark";

  const [fileIdInput, setFileIdInput] = React.useState("");
  const [includeTransitive, setIncludeTransitive] = React.useState(false);

  const [isLoading, setIsLoading] = React.useState(false);
  const [apiError, setApiError] = React.useState<string | null>(null);
  const [activeFileDetails, setActiveFileDetails] =
    React.useState<FileDependencyResponse | null>(null);

  const [selectedNodeData, setSelectedNodeData] =
    React.useState<GraphNodeData | null>(null);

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

  const handleFetchFileDependencies = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();

    const trimmed = fileIdInput.trim();
    if (!trimmed) {
      setApiError("Please enter a valid File UUID to inspect.");
      return;
    }

    setApiError(null);
    setIsLoading(true);
    setSelectedNodeData(null);

    try {
      const result = await getFileDependencies(trimmed);
      setActiveFileDetails(result);
    } catch (err: unknown) {
      if (err instanceof ApiClientError) {
        setApiError(
          err.status === 404
            ? `Repository file "${trimmed}" not found in the database.`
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
      <Card className="shadow-card hover:shadow-hover hover:border-border/80 transition-all duration-200">
        <CardContent className="pt-4 pb-4">
          <form
            onSubmit={handleFetchFileDependencies}
            className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 sm:gap-4"
          >
            <div className="flex-1 flex flex-col sm:flex-row sm:items-center gap-2.5">
              <label
                htmlFor="file-uuid-input"
                className="text-sm font-medium text-foreground whitespace-nowrap"
              >
                Inspect File UUID:
              </label>
              <Input
                id="file-uuid-input"
                name="fileId"
                placeholder="e.g. 550e8400-e29b-41d4-a716-446655440000"
                value={fileIdInput}
                onChange={(e) => {
                  setFileIdInput(e.target.value);
                  if (apiError) setApiError(null);
                }}
                disabled={isLoading}
                className="h-10 text-sm font-mono w-full sm:max-w-md"
              />
            </div>

            <div className="flex items-center justify-between sm:justify-start gap-3">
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
                disabled={isLoading}
                className="h-10 px-5 text-sm font-medium gap-2 shrink-0"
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
            </div>
          </form>

          {apiError && (
            <p className="text-xs text-destructive flex items-center gap-1 mt-2.5" role="alert">
              <AlertCircle className="h-3.5 w-3.5 shrink-0" />
              {apiError}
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
              <MiniMap
                className="hidden sm:block bg-card border border-border rounded-md overflow-hidden shadow-sm"
                nodeColor={(node) => {
                  const role = (node.data as { raw?: GraphNodeData })?.raw?.role;
                  if (role === "focal") return isDark ? "#3b82f6" : "#2563eb";
                  if (role === "dependency") return isDark ? "#38bdf8" : "#0284c7";
                  return isDark ? "#c084fc" : "#9333ea";
                }}
                maskColor={isDark ? "rgba(11, 17, 32, 0.7)" : "rgba(248, 250, 252, 0.7)"}
              />
            </ReactFlow>
          ) : (
            /* Empty State Overlay when no file dependency has been loaded */
            <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 p-6 text-center">
              <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-muted/40 text-muted-foreground">
                <GitFork className="h-6 w-6" />
              </div>
              <h3 className="text-sm font-semibold text-foreground">
                Repository-Wide Graph Endpoint Unavailable
              </h3>
              <p className="max-w-md text-xs text-muted-foreground leading-relaxed">
                The CodeAtlas backend currently isolates dependency analysis to individual files.
                Enter a verified file UUID above to visualize its dependency graph, or query symbols in Hybrid Reasoning.
              </p>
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
