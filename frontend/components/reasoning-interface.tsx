"use client";

import * as React from "react";
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  FileCode2,
  FileX,
  FolderGit2,
  GitBranch,
  Loader2,
  RefreshCw,
  Search,
  Sparkles,
} from "lucide-react";

import { queryRepository } from "@/lib/api";
import { ApiClientError } from "@/lib/api/client";
import { matchCitationToSource } from "@/lib/citation-matching";
import type { ExplorerSourceTarget } from "@/lib/source-navigation";
import type {
  CodeQueryResponse,
  RepositoryResponse,
} from "@/lib/types";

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
import { Textarea } from "@/components/ui/textarea";
import { SafeMarkdown } from "./safe-markdown";

export interface ReasoningInterfaceProps {
  activeRepository: RepositoryResponse | null;
  onNavigateToRepositories: () => void;
  onOpenSourceInExplorer?: (target: ExplorerSourceTarget) => void;
}

export function ReasoningInterface({
  activeRepository,
  onNavigateToRepositories,
  onOpenSourceInExplorer,
}: ReasoningInterfaceProps) {
  const [query, setQuery] = React.useState("");
  const [limit, setLimit] = React.useState<number>(10);
  const [queryError, setQueryError] = React.useState<string | null>(null);
  const [limitError, setLimitError] = React.useState<string | null>(null);

  const [isQuerying, setIsQuerying] = React.useState(false);
  const [apiError, setApiError] = React.useState<string | null>(null);
  const [apiErrorCode, setApiErrorCode] = React.useState<string | null>(null);

  const [queryResponse, setQueryResponse] =
    React.useState<CodeQueryResponse | null>(null);
  const [selectedCitationIndex, setSelectedCitationIndex] = React.useState<
    number | null
  >(null);
  const [selectedSourceIndex, setSelectedSourceIndex] = React.useState<
    number | null
  >(null);

  const sourceRefs = React.useRef<(HTMLDivElement | null)[]>([]);

  const handleQueryChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setQuery(e.target.value);
    if (queryError) {
      setQueryError(null);
    }
    if (apiError) {
      setApiError(null);
      setApiErrorCode(null);
    }
  };

  const handleLimitChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const val = parseInt(e.target.value, 10);
    if (isNaN(val)) {
      setLimit(10);
      return;
    }
    setLimit(val);
    if (val < 1 || val > 100) {
      setLimitError("Retrieval limit must be between 1 and 100.");
    } else {
      setLimitError(null);
    }
  };

  const handleSubmit = async (e?: React.FormEvent) => {
    if (e) {
      e.preventDefault();
    }

    if (!activeRepository) {
      setApiError("Please select or ingest a repository before querying.");
      return;
    }

    if (isQuerying) {
      return; // Prevent duplicate submissions while in-flight
    }

    const trimmedQuery = query.trim();
    if (!trimmedQuery) {
      setQueryError("Please enter a question about the repository.");
      return;
    }

    if (limit < 1 || limit > 100) {
      setLimitError("Retrieval limit must be between 1 and 100.");
      return;
    }

    setQueryError(null);
    setLimitError(null);
    setApiError(null);
    setApiErrorCode(null);
    setIsQuerying(true);
    setSelectedCitationIndex(null);
    setSelectedSourceIndex(null);

    try {
      const response = await queryRepository(activeRepository.id, {
        query: trimmedQuery,
        limit,
      });

      setQueryResponse(response);
    } catch (err: unknown) {
      if (err instanceof ApiClientError) {
        setApiError(err.message);
        setApiErrorCode(err.code || null);
      } else if (err instanceof Error) {
        setApiError(err.message);
      } else {
        setApiError("Failed to query the repository due to an unexpected error.");
      }
    } finally {
      setIsQuerying(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    // Support Cmd/Ctrl + Enter to submit query
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
      e.preventDefault();
      handleSubmit();
    }
  };

  const handleCitationClick = (citationIndex: number) => {
    if (!queryResponse) return;

    const citation = queryResponse.citations[citationIndex];
    const match = matchCitationToSource(citation, queryResponse.sources);

    if (selectedCitationIndex === citationIndex) {
      // Toggle selection off
      setSelectedCitationIndex(null);
      setSelectedSourceIndex(null);
    } else {
      setSelectedCitationIndex(citationIndex);
      if (match.matchedSourceIndex >= 0) {
        setSelectedSourceIndex(match.matchedSourceIndex);
        // Smooth scroll to the matched source card
        const el = sourceRefs.current[match.matchedSourceIndex];
        if (el) {
          el.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
      } else {
        setSelectedSourceIndex(null);
      }
    }

    if (onOpenSourceInExplorer) {
      if (match.matchedSource) {
        onOpenSourceInExplorer({
          filePath: match.matchedSource.file_path,
          startLine: citation.start_line ?? match.matchedSource.start_line,
          endLine: citation.end_line ?? match.matchedSource.end_line,
        });
      } else if (
        citation.file_path &&
        (citation.status === "verified" || citation.status === "out_of_bounds")
      ) {
        onOpenSourceInExplorer({
          filePath: citation.file_path,
          startLine: citation.start_line ?? undefined,
          endLine: citation.end_line ?? undefined,
        });
      }
    }
  };

  const handleSourceClick = (sourceIndex: number) => {
    if (!queryResponse) return;
    const source = queryResponse.sources[sourceIndex];
    if (!source) return;
    setSelectedSourceIndex(sourceIndex);
    onOpenSourceInExplorer?.({
      filePath: source.file_path,
      startLine: source.start_line,
      endLine: source.end_line,
    });
  };

  const handleCardKeyDown = (
    e: React.KeyboardEvent<HTMLDivElement>,
    onActivate: () => void,
  ) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onActivate();
    }
  };

  // Render empty state if no active repository
  if (!activeRepository) {
    return (
      <div className="w-full max-w-3xl mx-auto my-8 md:my-14 p-8 md:p-12 text-center rounded-2xl border border-border bg-card/60 shadow-card hover:shadow-hover hover:border-border/80 transition-all duration-200 space-y-6">
        <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-primary/10 text-primary mx-auto ring-1 ring-primary/20">
          <Search className="h-8 w-8" />
        </div>

        <div className="space-y-2 max-w-lg mx-auto">
          <h2 className="text-2xl md:text-3xl font-bold tracking-tight text-foreground">
            Understand your codebase with AI
          </h2>
          <p className="text-sm md:text-base text-muted-foreground leading-relaxed">
            Import and index a repository to ask questions using retrieved code evidence and verified citations.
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
              Vector &amp; Graph Grounding
            </span>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Retrieves code using pgvector embeddings and symbol relationships.
            </p>
          </div>
          <div className="rounded-xl border border-border/80 bg-muted/20 p-3.5 space-y-1 shadow-2xs hover:shadow-subtle hover:border-border transition-all duration-150">
            <span className="text-xs font-semibold text-foreground block">
              Reciprocal Rank Fusion
            </span>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Fuses vector similarity and graph topology rankings seamlessly.
            </p>
          </div>
          <div className="rounded-xl border border-border/80 bg-muted/20 p-3.5 space-y-1 shadow-2xs hover:shadow-subtle hover:border-border transition-all duration-150">
            <span className="text-xs font-semibold text-foreground block">
              Validated Citations
            </span>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Verifies citations against actual retrieved source chunk line boundaries.
            </p>
          </div>
        </div>
      </div>
    );
  }

  // Citation counts summary
  const citationStats = queryResponse
    ? {
        total: queryResponse.citations.length,
        verified: queryResponse.citations.filter((c) => c.status === "verified").length,
        outOfBounds: queryResponse.citations.filter((c) => c.status === "out_of_bounds").length,
        unretrieved: queryResponse.citations.filter((c) => c.status === "unretrieved_file").length,
        malformed: queryResponse.citations.filter((c) => c.status === "malformed").length,
      }
    : null;

  return (
    <div className="flex flex-col gap-6 w-full">
      {/* Active Repository Context Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-4">
        <div className="space-y-1">
          <h2 className="text-2xl md:text-3xl font-bold tracking-tight text-foreground flex items-center gap-2.5">
            <Search className="h-6 w-6 text-primary" />
            Hybrid Code Reasoning
          </h2>
          <p className="text-sm md:text-base text-muted-foreground leading-relaxed">
            Ask natural language questions grounded in dense vector search, graph expansion, and verified citations.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="flex items-center gap-2 rounded-lg border border-border bg-card px-3.5 py-1.5 text-sm shadow-xs">
            <FolderGit2 className="h-4 w-4 text-primary" />
            <span className="font-semibold text-foreground">{activeRepository.name}</span>
            <span className="text-muted-foreground flex items-center gap-1">
              <GitBranch className="h-3.5 w-3.5" />
              {activeRepository.branch}
            </span>
            <Badge variant="secondary" className="font-mono text-xs h-4.5 px-2 ml-1">
              {activeRepository.file_count} files
            </Badge>
          </div>
        </div>
      </div>

      {/* Query Input Card */}
      <Card className="shadow-card hover:shadow-hover hover:border-border/80 transition-all duration-200">
        <form onSubmit={handleSubmit} noValidate>
          <CardHeader className="pb-3 border-b border-border/60">
            <CardTitle className="text-base font-semibold">Question</CardTitle>
            <CardDescription className="text-xs md:text-sm">
              Describe what you want to understand about the codebase (e.g. architecture, authentication flows, data models).
            </CardDescription>
          </CardHeader>

          <CardContent className="space-y-4 pt-4">
            {activeRepository.embedding_status === "unavailable" && (
              <div
                role="status"
                className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3.5 text-xs space-y-1 text-amber-800 dark:text-amber-300"
              >
                <div className="flex items-center gap-2 font-semibold">
                  <AlertTriangle className="h-4 w-4 shrink-0" />
                  <span>Semantic embeddings are unavailable for this repository</span>
                </div>
                <p className="leading-relaxed pl-6">
                  Structural indexing completed, but vector embeddings were not generated (embedding provider unavailable during ingestion). Code Explorer and Dependency Graph remain available; semantic retrieval requires embeddings.
                </p>
              </div>
            )}

            {activeRepository.embedding_status === "partial" && (
              <div
                role="status"
                className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3.5 text-xs space-y-1 text-amber-800 dark:text-amber-300"
              >
                <div className="flex items-center gap-2 font-semibold">
                  <AlertTriangle className="h-4 w-4 shrink-0" />
                  <span>Partial semantic embedding coverage</span>
                </div>
                <p className="leading-relaxed pl-6">
                  Only {activeRepository.embedded_chunks ?? 0} of {activeRepository.total_chunks ?? 0} code chunks have vector embeddings. Retrieval results may be incomplete.
                </p>
              </div>
            )}

            <div className="space-y-2">
              <label
                htmlFor="query-input"
                className="text-sm font-medium text-foreground flex items-center justify-between"
              >
                <span>Codebase Question <span className="text-destructive">*</span></span>
                <span className="text-xs text-muted-foreground font-mono">Press Cmd+Enter to submit</span>
              </label>
              <Textarea
                id="query-input"
                name="query"
                placeholder="Where is user authentication handled and what dependencies does it import?"
                value={query}
                onChange={handleQueryChange}
                onKeyDown={handleKeyDown}
                disabled={isQuerying}
                rows={4}
                aria-invalid={!!queryError}
                aria-describedby={queryError ? "query-error" : undefined}
                className={`text-sm md:text-base ${queryError ? "border-destructive focus-visible:ring-destructive/20" : ""}`}
                required
              />
              {queryError && (
                <p id="query-error" className="text-xs text-destructive flex items-center gap-1" role="alert">
                  <AlertCircle className="h-3.5 w-3.5" />
                  {queryError}
                </p>
              )}
            </div>

            {/* Limit Selector */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
              <div className="flex items-center gap-2.5">
                <label htmlFor="limit-input" className="text-sm font-medium text-foreground whitespace-nowrap">
                  Retrieval Chunk Budget:
                </label>
                <Input
                  id="limit-input"
                  name="limit"
                  type="number"
                  min={1}
                  max={100}
                  value={limit}
                  onChange={handleLimitChange}
                  disabled={isQuerying}
                  className="w-24 h-9 text-sm font-mono"
                  aria-invalid={!!limitError}
                />
                <span className="text-xs text-muted-foreground">(1–100 chunks, default 10)</span>
              </div>

              {limitError && (
                <p className="text-xs text-destructive flex items-center gap-1" role="alert">
                  <AlertCircle className="h-3 w-3" />
                  {limitError}
                </p>
              )}
            </div>

            {/* In-Flight Synchronous Notice */}
            {isQuerying && (
              <div
                className="rounded-lg border border-primary/20 bg-primary/5 p-3.5 text-xs space-y-1.5 animate-in fade-in duration-200"
                role="status"
                aria-live="polite"
              >
                <div className="flex items-center gap-2 font-medium text-foreground">
                  <Loader2 className="h-4 w-4 animate-spin text-primary" />
                  <span>Reasoning over codebase...</span>
                </div>
                <p className="text-muted-foreground leading-relaxed pl-6">
                  Retrieving semantic chunks, expanding symbol graph neighbors, and generating an evidence-backed answer via Ollama. Local model reasoning typically takes 15–30 seconds.
                </p>
              </div>
            )}

            {/* API Error Display */}
            {apiError && !isQuerying && (
              <div
                className="rounded-lg border border-destructive/30 bg-destructive/10 p-3.5 text-xs space-y-2 animate-in fade-in duration-200"
                role="alert"
                aria-live="assertive"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-1.5 font-medium text-destructive">
                    <AlertCircle className="h-4 w-4 shrink-0" />
                    <span>Query Failed</span>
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
                <div className="pl-5.5 pt-1">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => handleSubmit()}
                    className="h-7 text-xs gap-1.5"
                  >
                    <RefreshCw className="h-3 w-3" />
                    Retry Query
                  </Button>
                </div>
              </div>
            )}
          </CardContent>

          <CardFooter className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-t border-border pt-3">
            <span className="text-[11px] text-muted-foreground text-center sm:text-left">
              Grounds answers on retrieved chunks. Queries and code snippets may be sent to external AI providers (Gemini/Groq) when hosted AI is enabled.
            </span>
            <Button
              type="submit"
              disabled={isQuerying}
              className="gap-2 w-full sm:w-auto"
            >
              {isQuerying ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Reasoning...
                </>
              ) : (
                <>
                  <Sparkles className="h-4 w-4" />
                  Ask Question
                </>
              )}
            </Button>
          </CardFooter>
        </form>
      </Card>

      {/* Query Results Section */}
      {queryResponse && (
        <div className="space-y-8 animate-in fade-in duration-300">
          {/* Answer Panel */}
          <Card className="border-primary/20 bg-card shadow-card hover:shadow-hover transition-all duration-200">
            <CardHeader className="pb-3 border-b border-border/60">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <div className="flex h-7 w-7 items-center justify-center rounded-md bg-primary/10 text-primary">
                    <Sparkles className="h-4 w-4" />
                  </div>
                  <CardTitle className="text-base">Evidence-Backed Answer</CardTitle>
                </div>
                <span className="text-xs text-muted-foreground font-mono">
                  {queryResponse.sources.length} sources &bull; {queryResponse.citations.length} citations
                </span>
              </div>
            </CardHeader>
            <CardContent className="pt-4 pb-6">
              <SafeMarkdown content={queryResponse.answer} />
            </CardContent>
          </Card>

          {/* Citations & Evidence Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
            {/* Left column: Validated Citations */}
            <div className="lg:col-span-5 space-y-4">
              <div className="flex items-center justify-between">
                <div className="space-y-0.5">
                  <h3 className="text-base font-semibold tracking-tight flex items-center gap-2">
                    <CheckCircle2 className="h-4.5 w-4.5 text-primary" />
                    Validated Citations
                  </h3>
                  <p className="text-xs text-muted-foreground">
                    Click a citation to locate its matching retrieved source chunk.
                  </p>
                </div>
                {citationStats && (
                  <Badge variant="secondary" className="font-mono text-xs">
                    {citationStats.verified} / {citationStats.total} verified
                  </Badge>
                )}
              </div>

              {queryResponse.citations.length === 0 ? (
                <Card className="border-dashed p-6 text-center">
                  <p className="text-sm text-muted-foreground">
                    No citations were extracted from the generated answer.
                  </p>
                </Card>
              ) : (
                <div className="space-y-3">
                  {queryResponse.citations.map((citation, idx) => {
                    const isSelected = selectedCitationIndex === idx;
                    const match = matchCitationToSource(citation, queryResponse.sources);

                    return (
                      <div
                        key={idx}
                        role="button"
                        tabIndex={0}
                        onClick={() => handleCitationClick(idx)}
                        onKeyDown={(e) => handleCardKeyDown(e, () => handleCitationClick(idx))}
                        className={`rounded-xl border p-3.5 text-sm transition-all duration-150 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 ${
                          isSelected
                            ? "border-primary bg-primary/5 shadow-subtle -translate-y-0.5"
                            : "border-border bg-card shadow-2xs hover:border-foreground/20 hover:bg-muted/40 hover:shadow-subtle hover:-translate-y-0.5"
                        }`}
                      >
                        <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-2">
                          <div className="space-y-1 min-w-0">
                            <code className="text-xs md:text-sm font-mono font-medium text-foreground bg-muted/60 px-2 py-0.5 rounded break-all inline-block">
                              {citation.raw_text}
                            </code>
                            <div className="text-xs text-muted-foreground break-all">
                              <span>{citation.file_path}</span>
                              {citation.start_line !== null && citation.end_line !== null && (
                                <span className="font-mono ml-1 font-medium">
                                  :{citation.start_line}-{citation.end_line}
                                </span>
                              )}
                            </div>
                          </div>

                          {/* Citation Status Badge */}
                          {citation.status === "verified" && (
                            <Badge variant="outline" className="border-emerald-500/40 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 gap-1 text-xs">
                              <CheckCircle2 className="h-3.5 w-3.5" />
                              Verified
                            </Badge>
                          )}
                          {citation.status === "out_of_bounds" && (
                            <Badge variant="outline" className="border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400 gap-1 text-xs">
                              <AlertCircle className="h-3.5 w-3.5" />
                              Out of Bounds
                            </Badge>
                          )}
                          {citation.status === "unretrieved_file" && (
                            <Badge variant="outline" className="border-rose-500/40 bg-rose-500/10 text-rose-600 dark:text-rose-400 gap-1 text-xs">
                              <FileX className="h-3.5 w-3.5" />
                              Unretrieved File
                            </Badge>
                          )}
                          {citation.status === "malformed" && (
                            <Badge variant="outline" className="border-slate-500/40 bg-slate-500/10 text-slate-600 dark:text-slate-400 gap-1 text-xs">
                              <AlertTriangle className="h-3.5 w-3.5" />
                              Malformed
                            </Badge>
                          )}
                        </div>

                        {/* Status explanation */}
                        <p className="mt-2.5 text-xs text-muted-foreground border-t border-border/50 pt-2 leading-relaxed">
                          {match.explanation}
                        </p>

                        {isSelected && match.matchedSourceIndex >= 0 && (
                          <div className="mt-2.5 text-xs font-medium text-primary flex items-center gap-1.5">
                            <span>Highlighted in Evidence Chunk #{match.matchedSourceIndex + 1}</span>
                            <ArrowRight className="h-3.5 w-3.5" />
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Right column: Retrieved Evidence Sources */}
            <div className="lg:col-span-7 space-y-4">
              <div className="space-y-0.5">
                <h3 className="text-base font-semibold tracking-tight flex items-center gap-2">
                  <FileCode2 className="h-4.5 w-4.5 text-primary" />
                  Retrieved Grounding Sources ({queryResponse.sources.length})
                </h3>
                <p className="text-xs text-muted-foreground">
                  Ordered code chunks supplied as contextual grounding to the reasoning model.
                </p>
              </div>

              {queryResponse.sources.length === 0 ? (
                <Card className="border-dashed p-6 text-center">
                  <p className="text-sm text-muted-foreground">
                    No source chunks were retrieved for this query.
                  </p>
                </Card>
              ) : (
                <div className="space-y-3">
                  {queryResponse.sources.map((source, idx) => {
                    const isMatchedBySelectedCitation = selectedSourceIndex === idx;

                    return (
                      <div
                        key={idx}
                        role="button"
                        tabIndex={0}
                        aria-label={`Open ${source.file_path} lines ${source.start_line} to ${source.end_line} in Code Explorer`}
                        ref={(el) => {
                          sourceRefs.current[idx] = el;
                        }}
                        onClick={() => handleSourceClick(idx)}
                        onKeyDown={(e) => handleCardKeyDown(e, () => handleSourceClick(idx))}
                        className={`rounded-xl border p-4 text-sm space-y-3 transition-all duration-200 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary focus-visible:ring-offset-2 ${
                          isMatchedBySelectedCitation
                            ? "border-primary ring-2 ring-primary/30 bg-primary/5 shadow-card -translate-y-0.5"
                            : "border-border bg-card shadow-subtle hover:border-primary/40 hover:bg-muted/30 hover:shadow-card hover:-translate-y-0.5"
                        }`}
                      >
                        {/* Source Header */}
                        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-border/60 pb-2.5">
                          <div className="flex items-center gap-2.5 min-w-0">
                            <span className="flex h-6 w-6 items-center justify-center rounded bg-muted font-mono text-xs font-bold text-muted-foreground shrink-0">
                              #{idx + 1}
                            </span>
                            <span className="font-mono text-sm font-semibold text-foreground truncate max-w-xs sm:max-w-sm">
                              {source.file_path}
                            </span>
                          </div>
                          <div className="flex items-center gap-2 shrink-0 self-start sm:self-center">
                            <Badge variant="secondary" className="font-mono text-xs">
                              {source.language}
                            </Badge>
                            {onOpenSourceInExplorer && (
                              <span className="inline-flex items-center gap-1 text-xs font-medium text-primary">
                                Open
                                <ArrowRight className="h-3 w-3" />
                              </span>
                            )}
                          </div>
                        </div>

                        {/* Chunk Lines & Symbol Identity */}
                        <div className="grid grid-cols-2 gap-2 text-xs">
                          <div>
                            <span className="text-muted-foreground">Chunk Range: </span>
                            <span className="font-mono font-medium text-foreground">
                              Lines {source.start_line}–{source.end_line}
                            </span>
                          </div>
                          <div>
                            <span className="text-muted-foreground">Primary Symbol: </span>
                            <span className="font-mono font-medium text-foreground">
                              {source.symbol_name}
                            </span>{" "}
                            <span className="text-muted-foreground">({source.symbol_kind})</span>
                          </div>
                          {source.parent_name && (
                            <div className="col-span-2">
                              <span className="text-muted-foreground">Enclosing Parent: </span>
                              <span className="font-mono font-medium text-foreground">
                                {source.parent_name}
                              </span>
                            </div>
                          )}
                        </div>

                        {/* Ranking & Score Metadata */}
                        <div className="rounded-lg border border-border/50 bg-muted/40 p-2.5 text-xs font-mono grid grid-cols-3 sm:grid-cols-4 gap-x-3 gap-y-1 text-muted-foreground">
                          <div>
                            <span>Score: </span>
                            <span className="text-foreground font-semibold">
                              {source.score.toFixed(4)}
                            </span>
                          </div>
                          <div>
                            <span>RRF: </span>
                            <span className="text-foreground">
                              {source.rrf_score.toFixed(4)}
                            </span>
                          </div>
                          {source.rerank_score !== null && (
                            <div>
                              <span>Rerank: </span>
                              <span className="text-foreground">
                                +{source.rerank_score.toFixed(4)}
                              </span>
                            </div>
                          )}
                          {source.vector_rank !== null && (
                            <div>
                              <span>Vector Rank: </span>
                              <span className="text-foreground">#{source.vector_rank}</span>
                            </div>
                          )}
                          {source.graph_rank !== null && (
                            <div>
                              <span>Graph Rank: </span>
                              <span className="text-foreground">#{source.graph_rank}</span>
                            </div>
                          )}
                          {source.graph_depth !== null && (
                            <div>
                              <span>Depth: </span>
                              <span className="text-foreground">{source.graph_depth}</span>
                            </div>
                          )}
                          {source.graph_direction && (
                            <div>
                              <span>Direction: </span>
                              <span className="text-foreground">{source.graph_direction}</span>
                            </div>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
