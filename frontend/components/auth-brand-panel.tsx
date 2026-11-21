"use client";

import * as React from "react";
import {
  Code2,
  GitFork,
  Layers,
  Sparkles,
  ShieldCheck,
  Terminal,
  Cpu,
  Boxes,
} from "lucide-react";

export function AuthBrandPanel() {
  return (
    <div className="relative h-full w-full flex flex-col justify-between p-8 xl:p-12 overflow-hidden bg-gradient-to-b from-[#080d19] via-[#0b1120] to-[#0f172a] text-slate-100 border-r border-[#26364d]/80 selection:bg-primary/30">
      {/* Background Ambient Glows & Grid Pattern */}
      <div
        className="pointer-events-none absolute inset-0 opacity-20"
        style={{
          backgroundImage: `radial-gradient(circle at 1px 1px, rgba(148, 163, 184, 0.25) 1px, transparent 0)`,
          backgroundSize: "24px 24px",
        }}
        aria-hidden="true"
      />
      <div
        className="pointer-events-none absolute -top-40 -left-40 h-96 w-96 rounded-full bg-blue-600/15 blur-3xl"
        aria-hidden="true"
      />
      <div
        className="pointer-events-none absolute bottom-10 right-0 h-80 w-80 rounded-full bg-cyan-500/10 blur-3xl"
        aria-hidden="true"
      />

      {/* Top Header: Brand Identity */}
      <div className="relative z-10 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 to-indigo-600 text-white shadow-lg shadow-blue-500/25 ring-1 ring-white/20">
            <Code2 className="h-6 w-6" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-bold text-lg tracking-tight text-white font-heading">
                CodeAtlas
              </span>
              <span className="rounded-md bg-blue-500/10 border border-blue-500/20 px-1.5 py-0.5 text-[11px] font-mono font-medium text-blue-400">
                v1.0
              </span>
            </div>
            <p className="text-xs text-slate-400 tracking-wide">
              Developer Code Intelligence Platform
            </p>
          </div>
        </div>

        <div className="hidden sm:flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-[#111c30]/90 border border-[#26364d] text-[11px] font-mono text-slate-300">
          <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
          <span>Local Engine Active</span>
        </div>
      </div>

      {/* Center Section: Value Proposition & Dependency Graph Visual */}
      <div className="relative z-10 my-auto py-8 space-y-8 max-w-xl">
        <div className="space-y-3">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-blue-950/60 border border-blue-800/40 text-blue-300 text-xs font-medium">
            <Terminal className="h-3.5 w-3.5 text-blue-400" />
            <span>Deterministic Architecture Ingestion</span>
          </div>
          <h1 className="text-3xl xl:text-4xl font-extrabold tracking-tight text-white leading-tight">
            Understand Your Codebase.{" "}
            <span className="bg-gradient-to-r from-blue-400 via-sky-300 to-indigo-300 bg-clip-text text-transparent">
              Beyond the Code.
            </span>
          </h1>
          <p className="text-sm xl:text-base text-slate-300 leading-relaxed">
            Explore repository architecture, uncover cross-file dependencies, and retrieve
            verified intelligence from your codebase.
          </p>
        </div>

        {/* Abstract Interconnected Dependency Graph SVG Visualization */}
        <div className="relative rounded-2xl border border-[#26364d] bg-[#111c30]/80 p-5 backdrop-blur-md shadow-2xl shadow-black/40 overflow-hidden">
          {/* Subtle grid background inside the card */}
          <div className="absolute inset-0 bg-gradient-to-b from-blue-500/[0.03] to-transparent pointer-events-none" />

          {/* Card Header Bar */}
          <div className="flex items-center justify-between pb-3 mb-2 border-b border-[#26364d]/60 text-xs text-slate-400 font-mono">
            <span className="flex items-center gap-1.5">
              <Cpu className="h-3.5 w-3.5 text-cyan-400" />
              <span>live_dependency_graph.map</span>
            </span>
            <span className="text-[11px] text-slate-400">HNSW Index • 1536d</span>
          </div>

          <div className="relative h-44 sm:h-48 w-full flex items-center justify-center">
            <svg
              className="absolute inset-0 h-full w-full"
              viewBox="0 0 460 190"
              fill="none"
              xmlns="http://www.w3.org/2000/svg"
              aria-label="CodeAtlas architectural dependency graph"
            >
              <defs>
                <linearGradient id="edgeGrad1" x1="0%" y1="0%" x2="100%" y2="0%">
                  <stop offset="0%" stopColor="#3b82f6" stopOpacity="0.8" />
                  <stop offset="100%" stopColor="#06b6d4" stopOpacity="0.8" />
                </linearGradient>
                <linearGradient id="edgeGrad2" x1="0%" y1="0%" x2="100%" y2="100%">
                  <stop offset="0%" stopColor="#6366f1" stopOpacity="0.8" />
                  <stop offset="100%" stopColor="#3b82f6" stopOpacity="0.8" />
                </linearGradient>
                <linearGradient id="coreGlow" x1="0%" y1="0%" x2="100%" y2="100%">
                  <stop offset="0%" stopColor="#3b82f6" />
                  <stop offset="100%" stopColor="#1d4ed8" />
                </linearGradient>
              </defs>

              {/* Edge Connections */}
              <path
                d="M 100 95 C 160 95, 170 95, 230 95"
                stroke="url(#edgeGrad1)"
                strokeWidth="2"
                strokeDasharray="4 4"
                className="animate-[pulse_4s_cubic-bezier(0.4,0,0.6,1)_infinite]"
              />
              <path
                d="M 230 95 C 280 95, 300 45, 360 45"
                stroke="url(#edgeGrad1)"
                strokeWidth="2"
              />
              <path
                d="M 230 95 C 280 95, 300 145, 360 145"
                stroke="url(#edgeGrad2)"
                strokeWidth="2"
              />
              <path
                d="M 100 95 C 100 45, 170 45, 230 95"
                stroke="#475569"
                strokeWidth="1.5"
                strokeDasharray="2 3"
                opacity="0.5"
              />
              <path
                d="M 360 45 C 400 45, 410 95, 360 145"
                stroke="#475569"
                strokeWidth="1.5"
                strokeDasharray="2 3"
                opacity="0.5"
              />

              {/* Node 1: Left - Ingestion Source */}
              <g className="cursor-default">
                <circle cx="100" cy="95" r="22" fill="#0f172a" stroke="#3b82f6" strokeWidth="2" />
                <circle cx="100" cy="95" r="6" fill="#60a5fa" />
                <text x="100" y="132" fill="#94a3b8" fontSize="11" fontFamily="ui-monospace, monospace" textAnchor="middle">
                  router.py
                </text>
              </g>

              {/* Node 2: Center - Core AST & Graph Hub */}
              <g className="cursor-default">
                <circle cx="230" cy="95" r="30" fill="url(#coreGlow)" stroke="#60a5fa" strokeWidth="2.5" />
                <circle cx="230" cy="95" r="8" fill="#ffffff" />
                <text x="230" y="142" fill="#e2e8f0" fontWeight="bold" fontSize="11" fontFamily="ui-monospace, monospace" textAnchor="middle">
                  AST Graph Core
                </text>
              </g>

              {/* Node 3: Top Right - Vector Embedding */}
              <g className="cursor-default">
                <circle cx="360" cy="45" r="20" fill="#0f172a" stroke="#06b6d4" strokeWidth="2" />
                <circle cx="360" cy="45" r="5" fill="#22d3ee" />
                <text x="360" y="20" fill="#94a3b8" fontSize="11" fontFamily="ui-monospace, monospace" textAnchor="middle">
                  pgvector (HNSW)
                </text>
              </g>

              {/* Node 4: Bottom Right - Reasoning & Citation */}
              <g className="cursor-default">
                <circle cx="360" cy="145" r="20" fill="#0f172a" stroke="#818cf8" strokeWidth="2" />
                <circle cx="360" cy="145" r="5" fill="#a5b4fc" />
                <text x="360" y="178" fill="#94a3b8" fontSize="11" fontFamily="ui-monospace, monospace" textAnchor="middle">
                  Verified Citation
                </text>
              </g>

              {/* Decorative Pulse Dots */}
              <circle cx="165" cy="95" r="3" fill="#38bdf8" className="animate-ping" />
              <circle cx="295" cy="70" r="2.5" fill="#22d3ee" />
              <circle cx="295" cy="120" r="2.5" fill="#818cf8" />
            </svg>
          </div>

          {/* Metadata Badges under SVG */}
          <div className="flex flex-wrap items-center justify-center gap-2 pt-2 border-t border-slate-800/60">
            <span className="inline-flex items-center gap-1 rounded bg-slate-800/80 px-2 py-0.5 text-[10px] font-mono text-cyan-300 border border-slate-700/60">
              <Boxes className="h-3 w-3" />
              AST::TreeSitter
            </span>
            <span className="inline-flex items-center gap-1 rounded bg-slate-800/80 px-2 py-0.5 text-[10px] font-mono text-blue-300 border border-slate-700/60">
              <GitFork className="h-3 w-3" />
              Bi-directional Graph
            </span>
            <span className="inline-flex items-center gap-1 rounded bg-slate-800/80 px-2 py-0.5 text-[10px] font-mono text-indigo-300 border border-slate-700/60">
              <ShieldCheck className="h-3 w-3" />
              Deterministic Grounding
            </span>
          </div>
        </div>

        {/* 3 Product Capability Highlights */}
        <div className="grid gap-3 pt-2">
          <div className="flex items-start gap-3.5 p-3 rounded-xl bg-[#111c30]/60 border border-[#26364d]/60 hover:border-[#26364d] transition-colors">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-blue-500/10 text-blue-400 border border-blue-500/20">
              <Layers className="h-4 w-4" />
            </div>
            <div className="space-y-0.5">
              <h3 className="text-xs font-semibold text-white tracking-wide">
                1. AST-Powered Code Intelligence
              </h3>
              <p className="text-xs text-slate-400 leading-normal">
                Multi-language Tree-sitter extraction parses symbol hierarchies, call chains, and lexical scopes without lossy heuristics.
              </p>
            </div>
          </div>

          <div className="flex items-start gap-3.5 p-3 rounded-xl bg-[#111c30]/60 border border-[#26364d]/60 hover:border-[#26364d] transition-colors">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-cyan-500/10 text-cyan-400 border border-cyan-500/20">
              <GitFork className="h-4 w-4" />
            </div>
            <div className="space-y-0.5">
              <h3 className="text-xs font-semibold text-white tracking-wide">
                2. Interactive Dependency Analysis
              </h3>
              <p className="text-xs text-slate-400 leading-normal">
                Real-time import hierarchy modeling, transitive caller chains, and architectural ripple effects in Monaco &amp; React Flow.
              </p>
            </div>
          </div>

          <div className="flex items-start gap-3.5 p-3 rounded-xl bg-[#111c30]/60 border border-[#26364d]/60 hover:border-[#26364d] transition-colors">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
              <Sparkles className="h-4 w-4" />
            </div>
            <div className="space-y-0.5">
              <h3 className="text-xs font-semibold text-white tracking-wide">
                3. Citation-Verified AI Reasoning
              </h3>
              <p className="text-xs text-slate-400 leading-normal">
                Ground hybrid vector search and LLM insights in verified source code line citations with strict zero-hallucination guardrails.
              </p>
            </div>
          </div>
        </div>
      </div>

      {/* Footer / Security & Trust Metadata */}
      <div className="relative z-10 pt-4 border-t border-[#26364d]/80 flex items-center justify-between text-xs text-slate-400">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-emerald-400" />
          <span>Argon2id Encrypted • Zero-Trust Isolation</span>
        </div>
        <span className="font-mono text-[11px] text-slate-400">CodeAtlas v1.0</span>
      </div>
    </div>
  );
}
