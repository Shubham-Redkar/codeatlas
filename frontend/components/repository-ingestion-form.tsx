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
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 lg:gap-8 items-start w-full">
      {/* Left Column: Repository Action / Ingestion Workbench */}
      <div className="lg:col-span-7 space-y-6">
        {displayedRepo ? (
          /* Active Repository Details Card */
          <Card className="border-emerald-500/30 bg-card shadow-card hover:shadow-hover transition-all duration-200">
            <CardHeader className="pb-4 border-b border-border/60">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 shrink-0">
                    <CheckCircle2 className="h-6 w-6" />
                  </div>
                  <div className="space-y-0.5 min-w-0">
                    <CardTitle className="text-xl font-bold tracking-tight text-foreground">
                      Repository Successfully Ingested
                    </CardTitle>
                    <CardDescription className="text-sm text-muted-foreground">
                      AST symbol definitions extracted and dependency graph indexed.
                    </CardDescription>
                  </div>
                </div>
                <Badge
                  variant="outline"
                  className="border-emerald-500/40 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 font-mono text-xs px-2.5 py-0.5 shrink-0 self-start sm:self-center"
                >
                  Active Workspace
                </Badge>
              </div>
            </CardHeader>

            <CardContent className="space-y-5 pt-5">
              <div className="rounded-xl border border-border bg-muted/30 p-5 space-y-3.5">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1.5 border-b border-border/60 pb-3">
                  <span className="text-sm font-medium text-muted-foreground">
                    Repository Name
                  </span>
                  <span className="text-base font-semibold text-foreground flex items-center gap-2">
                    <FolderGit2 className="h-4.5 w-4.5 text-primary" />
                    {displayedRepo.name}
                  </span>
                </div>

                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1.5 border-b border-border/60 pb-3">
                  <span className="text-sm font-medium text-muted-foreground">
                    Source URL
                  </span>
                  <a
                    href={displayedRepo.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-sm font-mono text-primary hover:underline flex items-center gap-1.5 truncate max-w-sm"
                  >
                    <span className="truncate">{displayedRepo.url}</span>
                    <ExternalLink className="h-3.5 w-3.5 shrink-0" />
                  </a>
                </div>

                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1.5 border-b border-border/60 pb-3">
                  <span className="text-sm font-medium text-muted-foreground">
                    Branch Context
                  </span>
                  <span className="text-sm font-mono text-foreground flex items-center gap-1.5">
                    <GitBranch className="h-4 w-4 text-muted-foreground" />
                    {displayedRepo.branch}
                  </span>
                </div>

                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1.5 border-b border-border/60 pb-3">
                  <span className="text-sm font-medium text-muted-foreground">
                    Indexed Files
                  </span>
                  <Badge variant="secondary" className="font-mono text-xs px-2 py-0.5 w-fit">
                    {displayedRepo.file_count}{" "}
                    {displayedRepo.file_count === 1 ? "file" : "files"}
                  </Badge>
                </div>

                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1.5 pt-1">
                  <span className="text-sm font-medium text-muted-foreground">
                    Repository UUID
                  </span>
                  <div className="flex items-center gap-2">
                    <code className="text-xs font-mono bg-background px-2.5 py-1 rounded-md border border-border">
                      {displayedRepo.id}
                    </code>
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      onClick={() => handleCopyId(displayedRepo.id)}
                      title="Copy Repository UUID"
                      aria-label="Copy Repository UUID"
                    >
                      {copiedId ? (
                        <Check className="h-4 w-4 text-emerald-500" />
                      ) : (
                        <Copy className="h-4 w-4" />
                      )}
                    </Button>
                  </div>
                </div>
              </div>

              {/* Quick Navigation Action Grid */}
              {onNavigateToSection && (
                <div className="space-y-2.5 pt-1">
                  <span className="text-sm font-medium text-muted-foreground">
                    Next Exploration Actions
                  </span>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                    <Button
                      variant="outline"
                      size="default"
                      onClick={() => onNavigateToSection("explorer")}
                      className="justify-start gap-2 h-10 text-sm font-medium"
                    >
                      <FileCode2 className="h-4 w-4 text-primary" />
                      <span>Code Explorer</span>
                    </Button>
                    <Button
                      variant="outline"
                      size="default"
                      onClick={() => onNavigateToSection("graph")}
                      className="justify-start gap-2 h-10 text-sm font-medium"
                    >
                      <GitFork className="h-4 w-4 text-primary" />
                      <span>Dependency Graph</span>
                    </Button>
                    <Button
                      variant="outline"
                      size="default"
                      onClick={() => onNavigateToSection("reasoning")}
                      className="justify-start gap-2 h-10 text-sm font-medium"
                    >
                      <Sparkles className="h-4 w-4 text-primary" />
                      <span>Hybrid Reasoning</span>
                    </Button>
                  </div>
                </div>
              )}
            </CardContent>

            <CardFooter className="flex flex-col-reverse sm:flex-row items-stretch sm:items-center justify-between gap-3 pt-4 border-t border-border/60">
              <Button
                variant="outline"
                size="sm"
                onClick={handleIngestAnother}
                className="gap-2 text-xs font-medium w-full sm:w-auto"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Ingest Another Repository
              </Button>
              <span className="text-xs text-muted-foreground text-center sm:text-right">
                Repository ready for exploration.
              </span>
            </CardFooter>
          </Card>
        ) : (
          /* Ingestion Input Form Card */
          <Card className="shadow-card hover:shadow-hover hover:border-border/80 transition-all duration-200">
            <CardHeader className="pb-4 border-b border-border/60">
              <div className="flex items-center gap-3">
                <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-primary/10 text-primary">
                  <FolderGit2 className="h-5.5 w-5.5" />
                </div>
                <div className="space-y-0.5">
                  <CardTitle className="text-xl font-bold tracking-tight text-foreground">
                    Ingest Git Repository
                  </CardTitle>
                  <CardDescription className="text-sm text-muted-foreground">
                    Clone and analyze a remote repository to build symbol indexes and dependency graphs.
                  </CardDescription>
                </div>
              </div>
            </CardHeader>

            <form onSubmit={handleSubmit} noValidate>
              <CardContent className="space-y-4 pt-5 pb-6">
                {/* Repository URL Input */}
                <div className="space-y-2">
                  <label
                    htmlFor="repository-url"
                    className="text-sm font-medium text-foreground flex items-center justify-between"
                  >
                    <span>
                      Repository Git URL <span className="text-destructive">*</span>
                    </span>
                    <Badge variant="outline" className="text-xs h-5 font-mono">
                      HTTP / HTTPS
                    </Badge>
                  </label>
                  <Input
                    id="repository-url"
                    name="url"
                    type="url"
                    placeholder="https://github.com/your-org/your-repository"
                    value={url}
                    onChange={handleUrlChange}
                    disabled={isSubmitting}
                    aria-invalid={!!urlError}
                    aria-describedby={urlError ? "repo-url-error" : "repo-url-hint"}
                    className={`h-11 text-sm md:text-base px-3.5 ${
                      urlError
                        ? "border-destructive focus-visible:ring-destructive/20"
                        : ""
                    }`}
                    required
                  />
                  {urlError ? (
                    <p
                      id="repo-url-error"
                      className="text-xs text-destructive flex items-center gap-1.5"
                      role="alert"
                    >
                      <AlertCircle className="h-3.5 w-3.5" />
                      {urlError}
                    </p>
                  ) : (
                    <p id="repo-url-hint" className="text-xs text-muted-foreground">
                      Enter any publicly accessible Git repository URL.
                    </p>
                  )}
                </div>

                {/* Optional Branch Input */}
                <div className="space-y-2">
                  <label
                    htmlFor="repository-branch"
                    className="text-sm font-medium text-foreground flex items-center justify-between"
                  >
                    <span>Branch Name</span>
                    <span className="text-xs text-muted-foreground">
                      Optional
                    </span>
                  </label>
                  <Input
                    id="repository-branch"
                    name="branch"
                    type="text"
                    placeholder="e.g. main, master, develop"
                    value={branch}
                    onChange={handleBranchChange}
                    disabled={isSubmitting}
                    aria-invalid={!!branchError}
                    aria-describedby={
                      branchError ? "repo-branch-error" : "repo-branch-hint"
                    }
                    className={`h-11 text-sm md:text-base px-3.5 ${
                      branchError
                        ? "border-destructive focus-visible:ring-destructive/20"
                        : ""
                    }`}
                  />
                  {branchError ? (
                    <p
                      id="repo-branch-error"
                      className="text-xs text-destructive flex items-center gap-1.5"
                      role="alert"
                    >
                      <AlertCircle className="h-3.5 w-3.5" />
                      {branchError}
                    </p>
                  ) : (
                    <p id="repo-branch-hint" className="text-xs text-muted-foreground">
                      Leave blank to use the repository&apos;s default branch.
                    </p>
                  )}
                </div>

                {/* API Error Notification */}
                {apiError && (
                  <div
                    className="rounded-xl border border-destructive/30 bg-destructive/10 p-3.5 text-xs text-destructive flex items-start gap-2.5"
                    role="alert"
                  >
                    <AlertCircle className="h-4 w-4 mt-0.5 shrink-0" />
                    <div>
                      <p className="font-semibold text-sm">Ingestion Failed</p>
                      <p className="text-xs mt-0.5 opacity-90">{apiError}</p>
                      {apiErrorCode && (
                        <p className="text-xs font-mono mt-1 opacity-75">
                          Code: {apiErrorCode}
                        </p>
                      )}
                    </div>
                  </div>
                )}
              </CardContent>

              <CardFooter className="flex flex-col-reverse sm:flex-row items-stretch sm:items-center justify-between gap-3 pt-3 border-t border-border/60">
                <span className="text-xs text-muted-foreground text-center sm:text-left">
                  AST symbol parsing &amp; vector embedding pipeline.
                </span>
                <Button
                  type="submit"
                  disabled={isSubmitting}
                  className="gap-2 h-11 px-6 text-sm font-medium w-full sm:w-auto min-w-[150px]"
                >
                  {isSubmitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      <span>Ingesting Codebase...</span>
                    </>
                  ) : (
                    <>
                      <Sparkles className="h-4 w-4" />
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
        <div className="space-y-1.5">
          <h3 className="text-base font-bold tracking-tight text-foreground flex items-center gap-2">
            <Layers className="h-4.5 w-4.5 text-primary" />
            CodeAtlas Intelligence Engine
          </h3>
          <p className="text-xs md:text-sm text-muted-foreground leading-relaxed">
            Deterministic code intelligence and verified reasoning pipeline for software repositories.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-4">
          {/* Capability 1: AST Symbols */}
          <div className="rounded-xl border border-border bg-card/60 p-4 shadow-subtle hover:border-border/90 hover:shadow-card transition-all duration-200">
            <div className="flex items-start gap-3">
              <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-blue-500/10 text-primary shrink-0 mt-0.5">
                <Code2 className="h-4 w-4" />
              </div>
              <div className="space-y-1 flex-1 min-w-0">
                <h4 className="text-sm font-semibold text-foreground tracking-tight">
                  1. AST Symbol &amp; Definition Indexing
                </h4>
                <p className="text-xs md:text-sm text-muted-foreground leading-relaxed">
                  Tree-sitter parses function signatures, class boundaries, and symbol declarations into structured database records.
                </p>
              </div>
            </div>
          </div>

          {/* Capability 2: Dependency Topologies */}
          <div className="rounded-xl border border-border bg-card/60 p-4 shadow-subtle hover:border-border/90 hover:shadow-card transition-all duration-200">
            <div className="flex items-start gap-3">
              <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-sky-500/10 text-sky-500 shrink-0 mt-0.5">
                <Network className="h-4 w-4" />
              </div>
              <div className="space-y-1 flex-1 min-w-0">
                <h4 className="text-sm font-semibold text-foreground tracking-tight">
                  2. Cross-File Dependency Topologies
                </h4>
                <p className="text-xs md:text-sm text-muted-foreground leading-relaxed">
                  Maps import declarations and module references to build direct and transitive dependency graphs for impact analysis.
                </p>
              </div>
            </div>
          </div>

          {/* Capability 3: Vector & Graph Retrieval */}
          <div className="rounded-xl border border-border bg-card/60 p-4 shadow-subtle hover:border-border/90 hover:shadow-card transition-all duration-200">
            <div className="flex items-start gap-3">
              <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-purple-500/10 text-purple-500 shrink-0 mt-0.5">
                <Search className="h-4 w-4" />
              </div>
              <div className="space-y-1 flex-1 min-w-0">
                <h4 className="text-sm font-semibold text-foreground tracking-tight">
                  3. Hybrid Semantic Vector &amp; Graph Retrieval
                </h4>
                <p className="text-xs md:text-sm text-muted-foreground leading-relaxed">
                  Combines dense vector embeddings with symbol graph expansion using Reciprocal Rank Fusion (RRF) for relevant context retrieval.
                </p>
              </div>
            </div>
          </div>

          {/* Capability 4: Verified Citations */}
          <div className="rounded-xl border border-border bg-card/60 p-4 shadow-subtle hover:border-border/90 hover:shadow-card transition-all duration-200">
            <div className="flex items-start gap-3">
              <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-emerald-500/10 text-emerald-500 shrink-0 mt-0.5">
                <ShieldCheck className="h-4 w-4" />
              </div>
              <div className="space-y-1 flex-1 min-w-0">
                <h4 className="text-sm font-semibold text-foreground tracking-tight">
                  4. Deterministic Evidence Citation Validation
                </h4>
                <p className="text-xs md:text-sm text-muted-foreground leading-relaxed">
                  Validates LLM citations against actual retrieved source chunk line boundaries to guarantee verifiable, hallucination-free answers.
                </p>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
