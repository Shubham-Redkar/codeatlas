"use client";

import * as React from "react";
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Code2,
  Copy,
  ExternalLink,
  FileCode2,
  FolderGit2,
  GitBranch,
  GitFork,
  Layers,
  Loader2,
  Network,
  RotateCcw,
  Search,
  ShieldCheck,
  Sparkles,
} from "lucide-react";

import { createRepository } from "@/lib/api";
import { ApiClientError } from "@/lib/api/client";
import type { RepositoryResponse } from "@/lib/types";
import { validateBranchName, validateRepositoryUrl } from "@/lib/validation";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";

export interface RepositoryIngestionFormProps {
  onSuccess?: (repository: RepositoryResponse) => void;
  activeRepository?: RepositoryResponse | null;
  onResetActive?: () => void;
  onNavigateToSection?: (section: "explorer" | "graph" | "reasoning") => void;
}

export function RepositoryIngestionForm({
  onSuccess,
  activeRepository,
  onResetActive,
  onNavigateToSection,
}: RepositoryIngestionFormProps) {
  const [url, setUrl] = React.useState("");
  const [branch, setBranch] = React.useState("");
  const [urlError, setUrlError] = React.useState<string | null>(null);
  const [branchError, setBranchError] = React.useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = React.useState(false);
  const [apiError, setApiError] = React.useState<string | null>(null);
  const [apiErrorCode, setApiErrorCode] = React.useState<string | null>(null);
  const [copiedId, setCopiedId] = React.useState(false);

  const displayedRepo = activeRepository;

  const handleUrlChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setUrl(e.target.value);
    if (urlError) setUrlError(null);
    if (apiError) {
      setApiError(null);
      setApiErrorCode(null);
    }
  };

  const handleBranchChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setBranch(e.target.value);
    if (branchError) setBranchError(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    if (isSubmitting) return;

    const urlValidation = validateRepositoryUrl(url);
    if (!urlValidation.isValid) {
      setUrlError(urlValidation.error || "Please enter a valid repository URL.");
      return;
    }

    const branchValidation = validateBranchName(branch);
    if (!branchValidation.isValid) {
      setBranchError(branchValidation.error || "Please enter a valid branch name.");
      return;
    }

    setUrlError(null);
    setBranchError(null);
    setApiError(null);
    setApiErrorCode(null);
    setIsSubmitting(true);

    try {
      const payload = {
        url: url.trim(),
        branch: branch.trim() ? branch.trim() : undefined,
      };

      const result = await createRepository(payload);
      setUrl("");
      setBranch("");
      if (onSuccess) {
        onSuccess(result);
      }
    } catch (err: unknown) {
      if (err instanceof ApiClientError) {
        setApiError(err.message);
        setApiErrorCode(err.code || null);
      } else if (err instanceof Error) {
        setApiError(err.message);
      } else {
        setApiError("Failed to ingest repository due to an unexpected error.");
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleCopyId = (id: string) => {
    if (typeof navigator !== "undefined" && navigator?.clipboard) {
      navigator.clipboard.writeText(id).then(() => {
        setCopiedId(true);
        setTimeout(() => setCopiedId(false), 2000);
      });
    }
  };

  const handleIngestAnother = () => {
    setUrl("");
    setBranch("");
    setUrlError(null);
    setBranchError(null);
    setApiError(null);
    setApiErrorCode(null);
    if (onResetActive) {
      onResetActive();
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start w-full">
      {/* Left Column: Repository Action / Ingestion Workbench */}
      <div className="lg:col-span-7 space-y-6">
        {displayedRepo ? (
          /* Active Repository Details Card */
          <Card className="border-emerald-500/30 bg-card shadow-sm">
            <CardHeader className="pb-4 border-b border-border/60">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
                    <CheckCircle2 className="h-5 w-5" />
                  </div>
                  <div>
                    <CardTitle className="text-base font-semibold">
                      Repository Successfully Ingested
                    </CardTitle>
                    <CardDescription className="text-xs">
                      AST symbol definitions extracted and dependency graph indexed.
                    </CardDescription>
                  </div>
                </div>
                <Badge
                  variant="outline"
                  className="border-emerald-500/40 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 font-mono text-[11px]"
                >
                  Active Workspace
                </Badge>
              </div>
            </CardHeader>

            <CardContent className="space-y-4 pt-5">
              <div className="rounded-lg border border-border bg-muted/30 p-4 space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 border-b border-border/60 pb-2.5">
                  <span className="text-xs font-medium text-muted-foreground">
                    Repository Name
                  </span>
                  <span className="text-sm font-semibold text-foreground flex items-center gap-1.5">
                    <FolderGit2 className="h-4 w-4 text-primary" />
                    {displayedRepo.name}
                  </span>
                </div>

                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 border-b border-border/60 pb-2.5">
                  <span className="text-xs font-medium text-muted-foreground">
                    Source URL
                  </span>
                  <a
                    href={displayedRepo.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-xs font-mono text-primary hover:underline flex items-center gap-1 truncate max-w-sm"
                  >
                    <span className="truncate">{displayedRepo.url}</span>
                    <ExternalLink className="h-3 w-3 shrink-0" />
                  </a>
                </div>

                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 border-b border-border/60 pb-2.5">
                  <span className="text-xs font-medium text-muted-foreground">
                    Branch Context
                  </span>
                  <span className="text-xs font-mono text-foreground flex items-center gap-1">
                    <GitBranch className="h-3.5 w-3.5 text-muted-foreground" />
                    {displayedRepo.branch}
                  </span>
                </div>

                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 border-b border-border/60 pb-2.5">
                  <span className="text-xs font-medium text-muted-foreground">
                    Indexed Files
                  </span>
                  <Badge variant="secondary" className="font-mono text-xs w-fit">
                    {displayedRepo.file_count}{" "}
                    {displayedRepo.file_count === 1 ? "file" : "files"}
                  </Badge>
                </div>

                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 pt-0.5">
                  <span className="text-xs font-medium text-muted-foreground">
                    Repository UUID
                  </span>
                  <div className="flex items-center gap-2">
                    <code className="text-[11px] font-mono bg-background px-2 py-0.5 rounded border border-border">
                      {displayedRepo.id}
                    </code>
                    <Button
                      variant="ghost"
                      size="icon-xs"
                      onClick={() => handleCopyId(displayedRepo.id)}
                      title="Copy Repository UUID"
                      aria-label="Copy Repository UUID"
                    >
                      {copiedId ? (
                        <Check className="h-3.5 w-3.5 text-emerald-500" />
                      ) : (
                        <Copy className="h-3.5 w-3.5" />
                      )}
                    </Button>
                  </div>
                </div>
              </div>

              {/* Quick Navigation Action Grid */}
              {onNavigateToSection && (
                <div className="space-y-2 pt-1">
                  <span className="text-xs font-medium text-muted-foreground">
                    Next Exploration Actions
                  </span>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => onNavigateToSection("explorer")}
                      className="justify-start gap-2 h-9 text-xs"
                    >
                      <FileCode2 className="h-3.5 w-3.5 text-primary" />
                      <span>Code Explorer</span>
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => onNavigateToSection("graph")}
                      className="justify-start gap-2 h-9 text-xs"
                    >
                      <GitFork className="h-3.5 w-3.5 text-primary" />
                      <span>Dependency Graph</span>
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => onNavigateToSection("reasoning")}
                      className="justify-start gap-2 h-9 text-xs"
                    >
                      <Sparkles className="h-3.5 w-3.5 text-primary" />
                      <span>Hybrid Reasoning</span>
                    </Button>
                  </div>
                </div>
              )}
            </CardContent>

            <CardFooter className="flex items-center justify-between pt-3 border-t border-border/60">
              <Button
                variant="outline"
                size="sm"
                onClick={handleIngestAnother}
                className="gap-1.5 text-xs"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Ingest Another Repository
              </Button>
              <span className="text-xs text-muted-foreground">
                Repository ready for exploration.
              </span>
            </CardFooter>
          </Card>
        ) : (
          /* Ingestion Input Form Card */
          <Card className="shadow-sm">
            <CardHeader className="pb-4">
              <div className="flex items-center gap-3">
                <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary/10 text-primary">
                  <FolderGit2 className="h-5 w-5" />
                </div>
                <div>
                  <CardTitle className="text-base font-semibold">
                    Ingest Git Repository
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Clone and analyze a remote repository to build symbol indexes and dependency graphs.
                  </CardDescription>
                </div>
              </div>
            </CardHeader>

            <form onSubmit={handleSubmit} noValidate>
              <CardContent className="space-y-4">
                {/* Repository URL Input */}
                <div className="space-y-1.5">
                  <label
                    htmlFor="repository-url"
                    className="text-xs font-medium text-foreground flex items-center justify-between"
                  >
                    <span>
                      Repository Git URL <span className="text-destructive">*</span>
                    </span>
                    <Badge variant="outline" className="text-[10px] h-4 font-mono">
                      HTTP / HTTPS
                    </Badge>
                  </label>
                  <Input
                    id="repository-url"
                    name="url"
                    type="url"
                    placeholder="https://github.com/pallets/flask"
                    value={url}
                    onChange={handleUrlChange}
                    disabled={isSubmitting}
                    aria-invalid={!!urlError}
                    aria-describedby={urlError ? "repo-url-error" : "repo-url-hint"}
                    className={
                      urlError
                        ? "border-destructive focus-visible:ring-destructive/20"
                        : ""
                    }
                    required
                  />
                  {urlError ? (
                    <p
                      id="repo-url-error"
                      className="text-xs text-destructive flex items-center gap-1"
                      role="alert"
                    >
                      <AlertCircle className="h-3 w-3" />
                      {urlError}
                    </p>
                  ) : (
                    <p id="repo-url-hint" className="text-[11px] text-muted-foreground">
                      Enter any publicly accessible Git repository URL.
                    </p>
                  )}
                </div>

                {/* Optional Branch Input */}
                <div className="space-y-1.5">
                  <label
                    htmlFor="repository-branch"
                    className="text-xs font-medium text-foreground flex items-center justify-between"
                  >
                    <span>Branch Name</span>
                    <span className="text-[11px] text-muted-foreground">
                      Optional
                    </span>
                  </label>
                  <Input
                    id="repository-branch"
                    name="branch"
                    type="text"
                    placeholder="main (leave blank for repository default)"
                    value={branch}
                    onChange={handleBranchChange}
                    disabled={isSubmitting}
                    aria-invalid={!!branchError}
                    aria-describedby={
                      branchError ? "repo-branch-error" : undefined
                    }
                    className={
                      branchError
                        ? "border-destructive focus-visible:ring-destructive/20"
                        : ""
                    }
                  />
                  {branchError && (
                    <p
                      id="repo-branch-error"
                      className="text-xs text-destructive flex items-center gap-1"
                      role="alert"
                    >
                      <AlertCircle className="h-3 w-3" />
                      {branchError}
                    </p>
                  )}
                </div>

                {/* API Error Notification */}
                {apiError && (
                  <div
                    className="rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-xs text-destructive flex items-start gap-2"
                    role="alert"
                  >
                    <AlertCircle className="h-4 w-4 mt-0.5 shrink-0" />
                    <div>
                      <p className="font-medium">Ingestion Failed</p>
                      <p className="text-[11px] mt-0.5 opacity-90">{apiError}</p>
                      {apiErrorCode && (
                        <p className="text-[10px] font-mono mt-1 opacity-75">
                          Code: {apiErrorCode}
                        </p>
                      )}
                    </div>
                  </div>
                )}
              </CardContent>

              <CardFooter className="flex items-center justify-between pt-2 border-t border-border/60">
                <span className="text-[11px] text-muted-foreground">
                  Fast clone, AST symbol parsing, &amp; vector embedding.
                </span>
                <Button
                  type="submit"
                  disabled={isSubmitting}
                  className="gap-2 text-xs font-medium min-w-[140px]"
                >
                  {isSubmitting ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      <span>Ingesting Codebase...</span>
                    </>
                  ) : (
                    <>
                      <Sparkles className="h-3.5 w-3.5" />
                      <span>Ingest Repository</span>
                    </>
                  )}
                </Button>
              </CardFooter>
            </form>
          </Card>
        )}
      </div>

      {/* Right Column: Platform Architecture & Capabilities Onboarding Guide */}
      <div className="lg:col-span-5 space-y-4">
        <div className="space-y-1">
          <h3 className="text-sm font-semibold tracking-tight text-foreground flex items-center gap-2">
            <Layers className="h-4 w-4 text-primary" />
            CodeAtlas Intelligence Engine
          </h3>
          <p className="text-xs text-muted-foreground">
            A deterministic code intelligence and verified reasoning pipeline for software repositories.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-3">
          {/* Capability 1 */}
          <div className="rounded-lg border border-border bg-card/60 p-3.5 space-y-1.5 shadow-xs">
            <div className="flex items-center gap-2">
              <div className="flex h-6 w-6 items-center justify-center rounded-md bg-blue-500/10 text-primary">
                <Code2 className="h-3.5 w-3.5" />
              </div>
              <h4 className="text-xs font-semibold text-foreground">
                1. AST Symbol &amp; Definition Indexing
              </h4>
            </div>
            <p className="text-[11px] text-muted-foreground leading-relaxed pl-8">
              Tree-sitter extracts function signatures, class boundaries, and symbol definitions into queryable SQLite records.
            </p>
          </div>

          {/* Capability 2 */}
          <div className="rounded-lg border border-border bg-card/60 p-3.5 space-y-1.5 shadow-xs">
            <div className="flex items-center gap-2">
              <div className="flex h-6 w-6 items-center justify-center rounded-md bg-sky-500/10 text-sky-500">
                <Network className="h-3.5 w-3.5" />
              </div>
              <h4 className="text-xs font-semibold text-foreground">
                2. Cross-File Dependency Topologies
              </h4>
            </div>
            <p className="text-[11px] text-muted-foreground leading-relaxed pl-8">
              Analyzes import declarations and file references to establish direct and transitive import graphs for impact analysis.
            </p>
          </div>

          {/* Capability 3 */}
          <div className="rounded-lg border border-border bg-card/60 p-3.5 space-y-1.5 shadow-xs">
            <div className="flex items-center gap-2">
              <div className="flex h-6 w-6 items-center justify-center rounded-md bg-purple-500/10 text-purple-500">
                <Search className="h-3.5 w-3.5" />
              </div>
              <h4 className="text-xs font-semibold text-foreground">
                3. Hybrid Dense Vector &amp; BM25 Retrieval
              </h4>
            </div>
            <p className="text-[11px] text-muted-foreground leading-relaxed pl-8">
              Combines semantic vector embeddings with keyword search via Reciprocal Rank Fusion (RRF) for accurate context grounding.
            </p>
          </div>

          {/* Capability 4 */}
          <div className="rounded-lg border border-border bg-card/60 p-3.5 space-y-1.5 shadow-xs">
            <div className="flex items-center gap-2">
              <div className="flex h-6 w-6 items-center justify-center rounded-md bg-emerald-500/10 text-emerald-500">
                <ShieldCheck className="h-3.5 w-3.5" />
              </div>
              <h4 className="text-xs font-semibold text-foreground">
                4. Verified Citation Validation
              </h4>
            </div>
            <p className="text-[11px] text-muted-foreground leading-relaxed pl-8">
              Cross-checks generated answer citations against actual retrieved source chunk line boundaries to prevent hallucinations.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
