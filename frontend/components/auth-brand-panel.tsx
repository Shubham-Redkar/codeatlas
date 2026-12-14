"use client";

import * as React from "react";
import {
  Code2,
  GitFork,
  ShieldCheck,
  Terminal,
  Cpu,
  Boxes,
} from "lucide-react";

export function AuthBrandPanel() {
  return (
    <aside
      data-testid="auth-brand-panel"
      className="hidden lg:flex flex-col justify-between relative min-w-0 h-full w-full p-6 xl:px-7 xl:py-6 2xl:p-12 overflow-hidden bg-gradient-to-b from-[#080d19] via-[#0b1120] to-[#0f172a] text-slate-100 border-r border-[#1e293b]/80 selection:bg-primary/30"
    >
      {/* Background Ambient Glows & Grid Pattern Contained */}
      <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden="true">
        <div
          className="absolute inset-0 opacity-20"
          style={{
            backgroundImage: `radial-gradient(circle at 1px 1px, rgba(148, 163, 184, 0.25) 1px, transparent 0)`,
            backgroundSize: "24px 24px",
          }}
        />
        <div className="absolute -top-32 -left-32 h-96 w-96 rounded-full bg-blue-600/15 blur-3xl" />
        <div className="absolute -bottom-32 -right-32 h-96 w-96 rounded-full bg-cyan-500/10 blur-3xl" />
      </div>

      {/* Top Zone: Brand Identity */}
      <div className="relative z-10 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 2xl:h-10 2xl:w-10 items-center justify-center rounded-xl bg-gradient-to-br from-blue-500 to-indigo-600 text-white shadow-lg shadow-blue-500/25 ring-1 ring-white/20">
            <Code2 className="h-5 w-5" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-bold text-base 2xl:text-lg tracking-tight text-white font-heading">
                CodeAtlas
              </span>
              <span className="rounded-md bg-blue-500/10 border border-blue-500/20 px-1.5 py-0.5 text-[10px] font-mono font-medium text-blue-400">
                v1.0
              </span>
            </div>
            <p className="text-[11px] 2xl:text-xs text-slate-400 tracking-wide">
              Developer Code Intelligence Platform
            </p>
          </div>
        </div>

        <div className="hidden sm:flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-[#111c30]/90 border border-[#26364d] text-[11px] font-mono text-slate-300">
          <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
          <span>Local Engine Active</span>
        </div>
      </div>

      {/* Center Zone: Headline, Supporting Description, and Architecture Visualization */}
      <div className="relative z-10 my-auto py-2 xl:py-4 2xl:py-6 space-y-3.5 2xl:space-y-6 max-w-[540px] w-full">
        <div className="space-y-2 2xl:space-y-3">
          <div className="inline-flex items-center gap-2 px-2.5 py-0.5 2xl:px-3 2xl:py-1 rounded-full bg-blue-950/60 border border-blue-800/40 text-blue-300 text-xs font-medium">
            <Terminal className="h-3.5 w-3.5 text-blue-400" />
            <span>Deterministic Architecture Ingestion</span>
          </div>
          <h1 className="text-2xl lg:text-[28px] xl:text-[30px] font-bold tracking-tight text-white leading-[1.25]">
            Deterministic Code Intelligence.{" "}
            <span className="bg-gradient-to-r from-blue-400 via-sky-300 to-indigo-300 bg-clip-text text-transparent">
              Verified at the AST Level.
            </span>
          </h1>
          <p className="text-xs 2xl:text-sm text-slate-300/90 leading-relaxed">
            Explore repository architecture, uncover cross-file dependencies, and reason
            over your codebase with strict citation grounding.
          </p>
        </div>

        {/* Centerpiece Architectural Dependency Graph Visualization */}
        <div className="relative rounded-2xl border border-[#26364d]/80 bg-[#111c30]/90 p-3.5 xl:p-4 2xl:p-5 backdrop-blur-md shadow-2xl shadow-black/50 overflow-hidden w-full">
          <div className="absolute inset-0 bg-gradient-to-b from-blue-500/[0.04] to-transparent pointer-events-none" />

          {/* Card Header Bar */}
          <div className="flex items-center justify-between pb-2 mb-1 border-b border-[#26364d]/60 text-xs text-slate-400 font-mono">
            <span className="flex items-center gap-1.5">
              <Cpu className="h-3.5 w-3.5 text-cyan-400" />
              <span>live_dependency_graph.map</span>
            </span>
            <span className="text-[11px] text-slate-400">HNSW Index • 1536d</span>
          </div>

          <div className="relative h-32 xl:h-36 2xl:h-44 w-full flex items-center justify-center">
            <svg
              className="absolute inset-0 h-full w-full"
              viewBox="0 0 460 160"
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
                d="M 90 80 C 150 80, 165 80, 230 80"
                stroke="url(#edgeGrad1)"
                strokeWidth="2"
                strokeDasharray="4 4"
                className="animate-[pulse_4s_cubic-bezier(0.4,0,0.6,1)_infinite]"
              />
              <path
                d="M 230 80 C 280 80, 310 35, 370 35"
                stroke="url(#edgeGrad1)"
                strokeWidth="2"
              />
              <path
                d="M 230 80 C 280 80, 310 125, 370 125"
                stroke="url(#edgeGrad2)"
                strokeWidth="2"
              />
              <path
                d="M 90 80 C 90 30, 160 30, 230 80"
                stroke="#475569"
                strokeWidth="1.5"
                strokeDasharray="2 3"
                opacity="0.4"
              />
              <path
                d="M 370 35 C 410 35, 410 125, 370 125"
                stroke="#475569"
                strokeWidth="1.5"
                strokeDasharray="2 3"
                opacity="0.4"
              />

              {/* Node 1: Left - Ingestion Source */}
              <g className="cursor-default">
                <circle cx="90" cy="80" r="22" fill="#0f172a" stroke="#3b82f6" strokeWidth="2" />
                <circle cx="90" cy="80" r="6" fill="#60a5fa" />
                <text x="90" y="116" fill="#94a3b8" fontSize="10.5" fontFamily="ui-monospace, monospace" textAnchor="middle">
                  router.py
                </text>
              </g>

              {/* Node 2: Center - Core AST & Graph Hub */}
              <g className="cursor-default">
                <circle cx="230" cy="80" r="28" fill="url(#coreGlow)" stroke="#60a5fa" strokeWidth="2.5" />
                <circle cx="230" cy="80" r="7.5" fill="#ffffff" />
                <text x="230" y="124" fill="#e2e8f0" fontWeight="bold" fontSize="11" fontFamily="ui-monospace, monospace" textAnchor="middle">
                  AST Graph Core
                </text>
              </g>

              {/* Node 3: Top Right - Vector Embedding */}
              <g className="cursor-default">
                <circle cx="370" cy="35" r="18" fill="#0f172a" stroke="#06b6d4" strokeWidth="2" />
                <circle cx="370" cy="35" r="4.5" fill="#22d3ee" />
                <text x="370" y="15" fill="#94a3b8" fontSize="10" fontFamily="ui-monospace, monospace" textAnchor="middle">
                  pgvector (HNSW)
                </text>
              </g>

              {/* Node 4: Bottom Right - Reasoning & Citation */}
              <g className="cursor-default">
                <circle cx="370" cy="125" r="18" fill="#0f172a" stroke="#818cf8" strokeWidth="2" />
                <circle cx="370" cy="125" r="4.5" fill="#a5b4fc" />
                <text x="370" y="156" fill="#94a3b8" fontSize="10" fontFamily="ui-monospace, monospace" textAnchor="middle">
                  Verified Citation
                </text>
              </g>

              {/* Decorative Pulse Dots */}
              <circle cx="155" cy="80" r="3" fill="#38bdf8" className="animate-ping" />
              <circle cx="300" cy="58" r="2.5" fill="#22d3ee" />
              <circle cx="300" cy="102" r="2.5" fill="#818cf8" />
            </svg>
          </div>

          {/* Technical Badges under SVG */}
          <div className="flex flex-wrap xl:flex-nowrap items-center justify-center gap-1.5 pt-2 border-t border-slate-800/60">
            <span className="inline-flex items-center gap-1 rounded-md bg-slate-800/80 px-2 py-0.5 text-[10.5px] font-mono text-cyan-300 border border-slate-700/60 whitespace-nowrap shrink-0">
              <Boxes className="h-3 w-3 shrink-0" />
              <span>AST::TreeSitter</span>
            </span>
            <span className="inline-flex items-center gap-1 rounded-md bg-slate-800/80 px-2 py-0.5 text-[10.5px] font-mono text-blue-300 border border-slate-700/60 whitespace-nowrap shrink-0">
              <GitFork className="h-3 w-3 shrink-0" />
              <span>Bi-directional Graph</span>
            </span>
            <span className="inline-flex items-center gap-1 rounded-md bg-slate-800/80 px-2 py-0.5 text-[10.5px] font-mono text-indigo-300 border border-slate-700/60 whitespace-nowrap shrink-0">
              <ShieldCheck className="h-3 w-3 shrink-0" />
              <span>Deterministic Grounding</span>
            </span>
          </div>
        </div>
      </div>

      {/* Bottom Zone: Security & Platform Footer */}
      <div className="relative z-10 pt-2.5 xl:pt-3 2xl:pt-4 border-t border-[#1e293b]/80 flex items-center justify-between text-xs text-slate-400 shrink-0">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-emerald-400" />
          <span>Argon2id Encrypted • Zero-Trust Tenant Isolation</span>
        </div>
        <span className="font-mono text-[11px] text-slate-400">CodeAtlas v1.0</span>
      </div>
    </aside>
  );
}
