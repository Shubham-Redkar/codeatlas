import { Button } from "@/components/ui/button";
import {
  Code2,
  FolderGit2,
  GitFork,
  Search,
  Sparkles,
  Terminal,
} from "lucide-react";

export default function Home() {
  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      {/* Top Header */}
      <header className="sticky top-0 z-50 flex h-14 items-center justify-between border-b border-border bg-background/80 px-6 backdrop-blur-sm">
        <div className="flex items-center gap-3">
          <div className="flex h-8 w-8 items-center justify-center rounded-md bg-primary text-primary-foreground shadow-sm">
            <Code2 className="h-5 w-5" />
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-base font-semibold tracking-tight">CodeAtlas</span>
            <span className="rounded bg-muted px-1.5 py-0.5 text-[11px] font-medium text-muted-foreground">
              v0.1.0
            </span>
          </div>
        </div>

        {/* Navigation placeholder */}
        <nav className="hidden items-center gap-1 md:flex">
          <span className="rounded-md px-3 py-1.5 text-xs font-medium text-muted-foreground hover:text-foreground cursor-pointer">
            Repositories
          </span>
          <span className="rounded-md px-3 py-1.5 text-xs font-medium text-muted-foreground hover:text-foreground cursor-pointer">
            Code Explorer
          </span>
          <span className="rounded-md px-3 py-1.5 text-xs font-medium text-muted-foreground hover:text-foreground cursor-pointer">
            Dependency Graph
          </span>
          <span className="rounded-md px-3 py-1.5 text-xs font-medium text-muted-foreground hover:text-foreground cursor-pointer">
            Reasoning & Query
          </span>
        </nav>

        <div className="flex items-center gap-2">
          <div className="flex items-center gap-1.5 rounded-full border border-border px-2.5 py-1 text-xs text-muted-foreground">
            <span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />
            <span>FastAPI: /api/backend</span>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 px-6 py-12 max-w-6xl mx-auto w-full flex flex-col gap-12">
        {/* Hero Section */}
        <section className="flex flex-col items-start gap-4 pt-4">
          <div className="inline-flex items-center gap-2 rounded-full border border-border bg-muted/50 px-3 py-1 text-xs font-medium text-muted-foreground">
            <Sparkles className="h-3.5 w-3.5 text-primary" />
            Deterministic Code Intelligence & LLM Reasoning
          </div>
          <h1 className="text-4xl font-bold tracking-tight sm:text-5xl">
            Explore, navigate, and reason over software repositories.
          </h1>
          <p className="max-w-2xl text-base text-muted-foreground leading-relaxed">
            CodeAtlas combines AST-based symbol parsing, persistent dependency graphs,
            hybrid semantic retrieval, and citation-verified LLM reasoning into a unified
            developer cockpit.
          </p>

          <div className="flex items-center gap-3 pt-2">
            <Button size="lg" className="gap-2">
              <FolderGit2 className="h-4 w-4" />
              Manage Repositories
            </Button>
            <Button variant="outline" size="lg" className="gap-2">
              <Terminal className="h-4 w-4" />
              Ask Reasoning Engine
            </Button>
          </div>
        </section>

        {/* Feature Cards Grid (Future View Placeholders) */}
        <section className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="flex flex-col gap-2 rounded-lg border border-border bg-card p-5 shadow-sm">
            <div className="flex h-9 w-9 items-center justify-center rounded-md bg-muted text-foreground">
              <FolderGit2 className="h-4 w-4" />
            </div>
            <h3 className="font-semibold text-sm">Repository Management</h3>
            <p className="text-xs text-muted-foreground leading-normal">
              Register local or remote Git repositories, monitor ingestion status,
              and track AST symbol extraction jobs.
            </p>
          </div>

          <div className="flex flex-col gap-2 rounded-lg border border-border bg-card p-5 shadow-sm">
            <div className="flex h-9 w-9 items-center justify-center rounded-md bg-muted text-foreground">
              <Code2 className="h-4 w-4" />
            </div>
            <h3 className="font-semibold text-sm">Code Explorer</h3>
            <p className="text-xs text-muted-foreground leading-normal">
              Browse repository file hierarchies with line-accurate citation
              navigation and Monaco Editor syntax integration.
            </p>
          </div>

          <div className="flex flex-col gap-2 rounded-lg border border-border bg-card p-5 shadow-sm">
            <div className="flex h-9 w-9 items-center justify-center rounded-md bg-muted text-foreground">
              <GitFork className="h-4 w-4" />
            </div>
            <h3 className="font-semibold text-sm">Dependency Graph</h3>
            <p className="text-xs text-muted-foreground leading-normal">
              Inspect file import relationships and symbol cross-references using
              interactive React Flow graph topologies.
            </p>
          </div>

          <div className="flex flex-col gap-2 rounded-lg border border-border bg-card p-5 shadow-sm">
            <div className="flex h-9 w-9 items-center justify-center rounded-md bg-muted text-foreground">
              <Search className="h-4 w-4" />
            </div>
            <h3 className="font-semibold text-sm">Hybrid Reasoning</h3>
            <p className="text-xs text-muted-foreground leading-normal">
              Query the codebase using dense embeddings, BM25 retrieval,
              and Ollama reasoning with deterministic citation validation.
            </p>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="border-t border-border py-6 px-6 text-center text-xs text-muted-foreground">
        <p>CodeAtlas Phase 7 — Next.js 15+ &bull; React 19 &bull; Tailwind CSS v4 &bull; shadcn/ui</p>
      </footer>
    </div>
  );
}
