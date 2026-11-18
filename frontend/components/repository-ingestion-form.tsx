"use client";

import * as React from "react";
import {
  AlertCircle,
  CheckCircle2,
  Copy,
  ExternalLink,
  FolderGit2,
  GitBranch,
  Loader2,
  RotateCcw,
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
}

export function RepositoryIngestionForm({
  onSuccess,
  activeRepository,
  onResetActive,
}: RepositoryIngestionFormProps) {
  const [url, setUrl] = React.useState("");
  const [branch, setBranch] = React.useState("");
  const [urlError, setUrlError] = React.useState<string | null>(null);
  const [branchError, setBranchError] = React.useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = React.useState(false);
  const [apiError, setApiError] = React.useState<string | null>(null);
  const [apiErrorCode, setApiErrorCode] = React.useState<string | null>(null);
  const [copiedId, setCopiedId] = React.useState(false);

  // Use either the freshly ingested repo from parent or local state
  const displayedRepo = activeRepository;

  const handleUrlChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setUrl(e.target.value);
    if (urlError) {
      setUrlError(null);
    }
    if (apiError) {
      setApiError(null);
      setApiErrorCode(null);
    }
  };

  const handleBranchChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    setBranch(e.target.value);
    if (branchError) {
      setBranchError(null);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    // Prevent duplicate submissions while in progress
    if (isSubmitting) {
      return;
    }

    // Client-side validations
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
    if (navigator?.clipboard) {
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

  // If a repository was successfully ingested, show the success confirmation card
  if (displayedRepo) {
    return (
      <div className="flex flex-col gap-6 w-full max-w-2xl mx-auto">
        <Card className="border-emerald-500/30 bg-card">
          <CardHeader className="pb-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <div className="flex h-8 w-8 items-center justify-center rounded-full bg-emerald-500/10 text-emerald-500">
                  <CheckCircle2 className="h-5 w-5" />
                </div>
                <div>
                  <CardTitle className="text-lg">Repository Ingested</CardTitle>
                  <CardDescription>
                    Codebase cloned, AST symbols indexed, and dependency graph generated.
                  </CardDescription>
                </div>
              </div>
              <Badge variant="outline" className="border-emerald-500/40 text-emerald-500 font-mono text-[11px]">
                Active
              </Badge>
            </div>
          </CardHeader>

          <CardContent className="space-y-4 pt-2">
            <div className="rounded-lg border border-border bg-muted/40 p-4 space-y-3">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 border-b border-border/60 pb-2.5">
                <span className="text-xs font-medium text-muted-foreground">Repository Name</span>
                <span className="text-sm font-semibold text-foreground flex items-center gap-1.5">
                  <FolderGit2 className="h-4 w-4 text-primary" />
                  {displayedRepo.name}
                </span>
              </div>

              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 border-b border-border/60 pb-2.5">
                <span className="text-xs font-medium text-muted-foreground">Repository ID</span>
                <div className="flex items-center gap-1.5">
                  <code className="text-xs font-mono bg-background px-2 py-0.5 rounded border border-border">
                    {displayedRepo.id}
                  </code>
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    onClick={() => handleCopyId(displayedRepo.id)}
                    title="Copy repository ID"
                    aria-label="Copy repository ID"
                  >
                    <Copy className="h-3 w-3" />
                  </Button>
                  {copiedId && (
                    <span className="text-[11px] text-emerald-500">Copied!</span>
                  )}
                </div>
              </div>

              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 border-b border-border/60 pb-2.5">
                <span className="text-xs font-medium text-muted-foreground">Source URL</span>
                <a
                  href={displayedRepo.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-xs font-mono text-primary hover:underline flex items-center gap-1 truncate max-w-xs"
                >
                  {displayedRepo.url}
                  <ExternalLink className="h-3 w-3 shrink-0" />
                </a>
              </div>

              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 border-b border-border/60 pb-2.5">
                <span className="text-xs font-medium text-muted-foreground">Branch</span>
                <span className="text-xs font-mono flex items-center gap-1">
                  <GitBranch className="h-3.5 w-3.5 text-muted-foreground" />
                  {displayedRepo.branch}
                </span>
              </div>

              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1">
                <span className="text-xs font-medium text-muted-foreground">Indexed Files</span>
                <Badge variant="secondary" className="font-mono text-xs">
                  {displayedRepo.file_count} {displayedRepo.file_count === 1 ? "file" : "files"}
                </Badge>
              </div>
            </div>
          </CardContent>

          <CardFooter className="flex items-center justify-between pt-2">
            <Button
              variant="outline"
              size="sm"
              onClick={handleIngestAnother}
              className="gap-1.5"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Ingest Another Repository
            </Button>
            <span className="text-xs text-muted-foreground">
              Repository is ready for workspace exploration.
            </span>
          </CardFooter>
        </Card>
      </div>
    );
  }

  // Ingestion input form
  return (
    <div className="flex flex-col gap-6 w-full max-w-2xl mx-auto">
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary/10 text-primary">
              <FolderGit2 className="h-4 w-4" />
            </div>
            <div>
              <CardTitle>Ingest Repository</CardTitle>
              <CardDescription>
                Import a Git repository to parse symbols, extract imports, and build code intelligence.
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
                <span className="text-[11px] text-muted-foreground">HTTP or HTTPS</span>
              </label>
              <Input
                id="repository-url"
                name="url"
                type="url"
                placeholder="https://github.com/owner/repository"
                value={url}
                onChange={handleUrlChange}
                disabled={isSubmitting}
                aria-invalid={!!urlError}
                aria-describedby={urlError ? "repo-url-error" : "repo-url-hint"}
                className={urlError ? "border-destructive focus-visible:ring-destructive/20" : ""}
                required
              />
              {urlError ? (
                <p id="repo-url-error" className="text-xs text-destructive flex items-center gap-1" role="alert">
                  <AlertCircle className="h-3 w-3" />
                  {urlError}
                </p>
              ) : (
                <p id="repo-url-hint" className="text-[11px] text-muted-foreground">
                  Public Git repositories accessible over HTTP/HTTPS.
                </p>
              )}
            </div>

            {/* Optional Branch Input */}
            <div className="space-y-1.5">
              <label
                htmlFor="repository-branch"
                className="text-xs font-medium text-foreground flex items-center justify-between"
              >
                <span>Branch</span>
                <span className="text-[11px] text-muted-foreground">Optional</span>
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
                aria-describedby={branchError ? "repo-branch-error" : undefined}
                className={branchError ? "border-destructive focus-visible:ring-destructive/20" : ""}
              />
              {branchError && (
                <p id="repo-branch-error" className="text-xs text-destructive flex items-center gap-1" role="alert">
                  <AlertCircle className="h-3 w-3" />
                  {branchError}
                </p>
              )}
            </div>

            {/* In-Flight Synchronous Notice */}
            {isSubmitting && (
              <div
                className="rounded-lg border border-primary/20 bg-primary/5 p-3.5 text-xs space-y-1.5 animate-in fade-in duration-200"
                role="status"
                aria-live="polite"
              >
                <div className="flex items-center gap-2 font-medium text-foreground">
                  <Loader2 className="h-4 w-4 animate-spin text-primary" />
                  <span>Cloning and analyzing repository...</span>
                </div>
                <p className="text-muted-foreground leading-relaxed pl-6">
                  CodeAtlas is currently cloning the repository and performing AST symbol analysis
                  and graph construction. This operation is synchronous and may take a few moments
                  depending on repository size.
                </p>
              </div>
            )}

            {/* Backend API Error Display */}
            {apiError && !isSubmitting && (
              <div
                className="rounded-lg border border-destructive/30 bg-destructive/10 p-3.5 text-xs space-y-1 animate-in fade-in duration-200"
                role="alert"
                aria-live="assertive"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-1.5 font-medium text-destructive">
                    <AlertCircle className="h-4 w-4 shrink-0" />
                    <span>Ingestion Failed</span>
                  </div>
                  {apiErrorCode && (
                    <Badge variant="destructive" className="font-mono text-[10px] uppercase">
                      {apiErrorCode}
                    </Badge>
                  )}
                </div>
                <p className="text-muted-foreground pl-5.5 leading-relaxed">
                  {apiError}
                </p>
              </div>
            )}
          </CardContent>

          <CardFooter className="flex items-center justify-between border-t border-border pt-4">
            <span className="text-[11px] text-muted-foreground">
              Press Enter or click Ingest to begin analysis.
            </span>
            <Button
              type="submit"
              disabled={isSubmitting}
              className="gap-2"
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Ingesting...
                </>
              ) : (
                <>
                  <Sparkles className="h-4 w-4" />
                  Ingest Repository
                </>
              )}
            </Button>
          </CardFooter>
        </form>
      </Card>
    </div>
  );
}
