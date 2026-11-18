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
  Loader2,
  RefreshCw,
  Search,
  Sparkles,
} from "lucide-react";

import { queryRepository } from "@/lib/api";
import { ApiClientError } from "@/lib/api/client";
import { matchCitationToSource } from "@/lib/citation-matching";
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
}

export function ReasoningInterface({
  activeRepository,
  onNavigateToRepositories,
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

    if (selectedCitationIndex === citationIndex) {
      // Toggle selection off
      setSelectedCitationIndex(null);
      setSelectedSourceIndex(null);
      return;
    }

    setSelectedCitationIndex(citationIndex);
    const citation = queryResponse.citations[citationIndex];
    const match = matchCitationToSource(citation, queryResponse.sources);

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
  };

  // Render empty state if no active repository
  if (!activeRepository) {
    return (
      <Card className="border-dashed max-w-2xl mx-auto">
        <CardHeader className="text-center items-center pb-2">
          <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-muted text-muted-foreground mb-2">
            <FolderGit2 className="h-6 w-6" />
          </div>
          <CardTitle className="text-base">No Repository Selected</CardTitle>
          <CardDescription className="max-w-md text-xs">
            Hybrid Reasoning requires an indexed repository to perform semantic retrieval
            and citation-verified reasoning.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex justify-center pb-6 pt-2">
          <Button
            onClick={onNavigateToRepositories}
            size="sm"
            className="gap-2"
          >
            <FolderGit2 className="h-4 w-4" />
            Go to Repository Ingestion
          </Button>
        </CardContent>
      </Card>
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
    <div className="flex flex-col gap-8 w-full max-w-5xl mx-auto">
      {/* Active Repository Context Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-border pb-4">
        <div>
          <h2 className="text-xl font-semibold tracking-tight flex items-center gap-2">
            <Search className="h-5 w-5 text-primary" />
            Hybrid Code Reasoning
          </h2>
          <p className="text-xs text-muted-foreground">
            Ask natural language questions grounded in dense vector search, graph expansion, and verified citations.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div className="flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 text-xs">
            <FolderGit2 className="h-3.5 w-3.5 text-primary" />
            <span className="font-semibold text-foreground">{activeRepository.name}</span>
            <span className="text-muted-foreground">({activeRepository.branch})</span>
            <Badge variant="outline" className="text-[10px] h-4 font-mono ml-1">
              {activeRepository.file_count} files
            </Badge>
          </div>
        </div>
      </div>

      {/* Query Input Card */}
      <Card>
        <form onSubmit={handleSubmit} noValidate>
          <CardHeader className="pb-3">
            <CardTitle className="text-sm font-medium">Question</CardTitle>
            <CardDescription className="text-xs">
              Describe what you want to understand about the codebase (e.g. architecture, authentication flows, data models).
            </CardDescription>
          </CardHeader>

          <CardContent className="space-y-4">
            <div className="space-y-1.5">
              <label
                htmlFor="query-input"
                className="text-xs font-medium text-foreground flex items-center justify-between"
              >
                <span>Codebase Question <span className="text-destructive">*</span></span>
                <span className="text-[11px] text-muted-foreground">Press Cmd+Enter to submit</span>
              </label>
              <Textarea
                id="query-input"
                name="query"
                placeholder="Where is user authentication handled and what dependencies does it import?"
                value={query}
                onChange={handleQueryChange}
                onKeyDown={handleKeyDown}
                disabled={isQuerying}
                rows={3}
                aria-invalid={!!queryError}
                aria-describedby={queryError ? "query-error" : undefined}
                className={queryError ? "border-destructive focus-visible:ring-destructive/20" : ""}
                required
              />
              {queryError && (
                <p id="query-error" className="text-xs text-destructive flex items-center gap-1" role="alert">
                  <AlertCircle className="h-3 w-3" />
                  {queryError}
                </p>
              )}
            </div>

            {/* Limit Selector */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
              <div className="flex items-center gap-2">
                <label htmlFor="limit-input" className="text-xs font-medium text-foreground whitespace-nowrap">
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
                  className="w-20 h-7 text-xs font-mono"
                  aria-invalid={!!limitError}
                />
                <span className="text-[11px] text-muted-foreground">(1–100 chunks, default 10)</span>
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
                  CodeAtlas is retrieving semantic chunks via pgvector, expanding graph neighbors,
                  and generating an evidence-backed answer through Ollama with deterministic citation validation.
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

          <CardFooter className="flex items-center justify-between border-t border-border pt-3">
            <span className="text-[11px] text-muted-foreground">
              Grounds answers exclusively on retrieved repository chunks.
            </span>
            <Button
              type="submit"
              disabled={isQuerying}
              className="gap-2"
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
          <Card className="border-primary/20 bg-card">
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
                  <h3 className="text-sm font-semibold tracking-tight flex items-center gap-1.5">
                    <CheckCircle2 className="h-4 w-4 text-primary" />
                    Validated Citations
                  </h3>
                  <p className="text-[11px] text-muted-foreground">
                    Click a citation to locate its matching retrieved source chunk.
                  </p>
                </div>
                {citationStats && (
                  <Badge variant="secondary" className="font-mono text-[10px]">
                    {citationStats.verified} / {citationStats.total} verified
                  </Badge>
                )}
              </div>

              {queryResponse.citations.length === 0 ? (
                <Card className="border-dashed p-4 text-center">
                  <p className="text-xs text-muted-foreground">
                    No citations were extracted from the generated answer.
                  </p>
                </Card>
              ) : (
                <div className="space-y-2.5">
                  {queryResponse.citations.map((citation, idx) => {
                    const isSelected = selectedCitationIndex === idx;
                    const match = matchCitationToSource(citation, queryResponse.sources);

                    return (
                      <div
                        key={idx}
                        onClick={() => handleCitationClick(idx)}
                        className={`rounded-lg border p-3 text-xs transition-all cursor-pointer ${
                          isSelected
                            ? "border-primary bg-primary/5 shadow-sm"
                            : "border-border bg-card hover:border-border/80 hover:bg-muted/30"
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="space-y-1">
                            <code className="text-xs font-mono font-medium text-foreground bg-muted/60 px-1.5 py-0.5 rounded">
                              {citation.raw_text}
                            </code>
                            <div className="text-[11px] text-muted-foreground">
                              <span>{citation.file_path}</span>
                              {citation.start_line !== null && citation.end_line !== null && (
                                <span className="font-mono ml-1">
                                  :{citation.start_line}-{citation.end_line}
                                </span>
                              )}
                            </div>
                          </div>

                          {/* Citation Status Badge */}
                          {citation.status === "verified" && (
                            <Badge variant="outline" className="border-emerald-500/40 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 gap-1 text-[10px]">
                              <CheckCircle2 className="h-3 w-3" />
                              Verified
                            </Badge>
                          )}
                          {citation.status === "out_of_bounds" && (
                            <Badge variant="outline" className="border-amber-500/40 bg-amber-500/10 text-amber-600 dark:text-amber-400 gap-1 text-[10px]">
                              <AlertCircle className="h-3 w-3" />
                              Out of Bounds
                            </Badge>
                          )}
                          {citation.status === "unretrieved_file" && (
                            <Badge variant="outline" className="border-rose-500/40 bg-rose-500/10 text-rose-600 dark:text-rose-400 gap-1 text-[10px]">
                              <FileX className="h-3 w-3" />
                              Unretrieved File
                            </Badge>
                          )}
                          {citation.status === "malformed" && (
                            <Badge variant="outline" className="border-slate-500/40 bg-slate-500/10 text-slate-600 dark:text-slate-400 gap-1 text-[10px]">
                              <AlertTriangle className="h-3 w-3" />
                              Malformed
                            </Badge>
                          )}
                        </div>

                        {/* Status explanation */}
                        <p className="mt-2 text-[11px] text-muted-foreground border-t border-border/50 pt-1.5 leading-normal">
                          {match.explanation}
                        </p>

                        {isSelected && match.matchedSourceIndex >= 0 && (
                          <div className="mt-2 text-[11px] font-medium text-primary flex items-center gap-1">
                            <span>Highlighted in Evidence Chunk #{match.matchedSourceIndex + 1}</span>
                            <ArrowRight className="h-3 w-3" />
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
                <h3 className="text-sm font-semibold tracking-tight flex items-center gap-1.5">
                  <FileCode2 className="h-4 w-4 text-primary" />
                  Retrieved Grounding Sources ({queryResponse.sources.length})
                </h3>
                <p className="text-[11px] text-muted-foreground">
                  Ordered code chunks supplied as contextual grounding to the reasoning model.
                </p>
              </div>

              {queryResponse.sources.length === 0 ? (
                <Card className="border-dashed p-4 text-center">
                  <p className="text-xs text-muted-foreground">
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
                        ref={(el) => {
                          sourceRefs.current[idx] = el;
                        }}
                        className={`rounded-lg border p-4 text-xs space-y-2.5 transition-all ${
                          isMatchedBySelectedCitation
                            ? "border-primary ring-2 ring-primary/30 bg-primary/5 shadow-md"
                            : "border-border bg-card"
                        }`}
                      >
                        {/* Source Header */}
                        <div className="flex items-start justify-between gap-2 border-b border-border/60 pb-2">
                          <div className="flex items-center gap-2">
                            <span className="flex h-5 w-5 items-center justify-center rounded bg-muted font-mono text-[10px] font-bold text-muted-foreground">
                              #{idx + 1}
                            </span>
                            <span className="font-mono text-xs font-semibold text-foreground truncate max-w-sm">
                              {source.file_path}
                            </span>
                          </div>
                          <Badge variant="secondary" className="font-mono text-[10px]">
                            {source.language}
                          </Badge>
                        </div>

                        {/* Chunk Lines & Symbol Identity */}
                        <div className="grid grid-cols-2 gap-2 text-[11px]">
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
                        <div className="rounded border border-border/50 bg-muted/40 p-2 text-[10px] font-mono grid grid-cols-3 sm:grid-cols-4 gap-x-2 gap-y-1 text-muted-foreground">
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
