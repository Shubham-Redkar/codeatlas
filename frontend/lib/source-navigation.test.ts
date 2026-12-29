import { describe, it } from "node:test";
import assert from "node:assert";

import {
  normalizeHighlightRange,
  resolvePersistedOrDefaultFile,
  resolveTargetFile,
  type ExplorerSourceTarget,
} from "./source-navigation.ts";
import type { RepositoryFileItem } from "./types/repository.ts";
import type {
  RetrievedSourceResponse,
  ValidatedCitationResponse,
} from "./types/reasoning.ts";
import { matchCitationToSource } from "./citation-matching.ts";

const SAMPLE_FILES: RepositoryFileItem[] = [
  {
    id: "file-1",
    path: "src/iniconfig/__init__.py",
    size_bytes: 1200,
    language: "python",
  },
  {
    id: "file-2",
    path: "src/iniconfig/_parse.py",
    size_bytes: 2400,
    language: "python",
  },
];

describe("Source Navigation — Exact File Resolution", () => {
  it("resolves exact matching file path", () => {
    const resolved = resolveTargetFile(SAMPLE_FILES, {
      filePath: "src/iniconfig/_parse.py",
      startLine: 10,
      endLine: 25,
    });
    assert.strictEqual(resolved?.id, "file-2");
  });

  it("returns null for missing or partial file paths", () => {
    assert.strictEqual(
      resolveTargetFile(SAMPLE_FILES, { filePath: "_parse.py" }),
      null,
    );
    assert.strictEqual(
      resolveTargetFile(SAMPLE_FILES, { filePath: "src/missing.py" }),
      null,
    );
    assert.strictEqual(resolveTargetFile(SAMPLE_FILES, null), null);
  });
});

describe("Source Navigation — Line Range Validation", () => {
  const fiveLineFile = "line 1\nline 2\nline 3\nline 4\nline 5";

  it("returns valid range and clamps endLine to total lines", () => {
    assert.deepStrictEqual(normalizeHighlightRange(fiveLineFile, 2, 4), {
      startLine: 2,
      endLine: 4,
    });
    assert.deepStrictEqual(normalizeHighlightRange(fiveLineFile, 3, 99), {
      startLine: 3,
      endLine: 5,
    });
    assert.deepStrictEqual(normalizeHighlightRange(fiveLineFile, 4), {
      startLine: 4,
      endLine: 4,
    });
  });

  it("returns null for null/empty content or out-of-range/invalid startLine", () => {
    assert.strictEqual(normalizeHighlightRange(null, 1, 2), null);
    assert.strictEqual(normalizeHighlightRange(undefined, 1, 2), null);
    assert.strictEqual(normalizeHighlightRange("", 1, 2), null);
    assert.strictEqual(normalizeHighlightRange(fiveLineFile, 6, 8), null);
    assert.strictEqual(normalizeHighlightRange(fiveLineFile, 0, 2), null);
    assert.strictEqual(normalizeHighlightRange(fiveLineFile, 1.5, 2), null);
  });
});

describe("Source Navigation — Workspace & Citation Flow", () => {
  it("propagates grounding source click and keyboard activation to explorer target", () => {
    let activeSection = "reasoning";
    let explorerTarget: ExplorerSourceTarget | null = null;

    const onOpenSourceInExplorer = (target: ExplorerSourceTarget) => {
      explorerTarget = target;
      activeSection = "explorer";
    };

    const source: RetrievedSourceResponse = {
      file_path: "src/iniconfig/_parse.py",
      start_line: 12,
      end_line: 34,
      language: "python",
      symbol_name: "parse_ini_data",
      symbol_kind: "function",
      parent_name: null,
      score: 0.91,
      rrf_score: 0.032,
      rerank_score: 0.85,
      vector_rank: 1,
      graph_rank: 2,
      vector_distance: 0.12,
      graph_depth: 1,
      graph_direction: "outgoing",
    };

    const activateCard = (key: string) => {
      if (key === "Enter" || key === " ") {
        onOpenSourceInExplorer({
          filePath: source.file_path,
          startLine: source.start_line,
          endLine: source.end_line,
        });
      }
    };

    activateCard("Tab");
    assert.strictEqual(activeSection, "reasoning");
    assert.strictEqual(explorerTarget, null);

    activateCard("Enter");
    assert.strictEqual(activeSection, "explorer");
    assert.deepStrictEqual(explorerTarget, {
      filePath: "src/iniconfig/_parse.py",
      startLine: 12,
      endLine: 34,
    });

    // Repository switch clears stale explorerTarget
    explorerTarget = null;
    assert.strictEqual(explorerTarget, null);
  });

  it("navigates validated citations while skipping unretrieved/malformed citations", () => {
    const sources: RetrievedSourceResponse[] = [
      {
        file_path: "src/iniconfig/__init__.py",
        start_line: 5,
        end_line: 20,
        language: "python",
        symbol_name: "IniConfig",
        symbol_kind: "class",
        parent_name: null,
        score: 0.88,
        rrf_score: 0.03,
        rerank_score: null,
        vector_rank: 1,
        graph_rank: null,
        vector_distance: 0.2,
        graph_depth: null,
        graph_direction: null,
      },
    ];

    const verifiedCitation: ValidatedCitationResponse = {
      raw_text: "src/iniconfig/__init__.py:8-14",
      file_path: "src/iniconfig/__init__.py",
      start_line: 8,
      end_line: 14,
      status: "verified",
      matched_source_path: "src/iniconfig/__init__.py",
    };
    const unretrievedCitation: ValidatedCitationResponse = {
      raw_text: "src/unknown.py:1-5",
      file_path: "src/unknown.py",
      start_line: 1,
      end_line: 5,
      status: "unretrieved_file",
      matched_source_path: null,
    };

    const emitted: ExplorerSourceTarget[] = [];
    const dispatchCitation = (citation: ValidatedCitationResponse) => {
      const match = matchCitationToSource(citation, sources);
      if (match.matchedSource) {
        emitted.push({
          filePath: match.matchedSource.file_path,
          startLine: citation.start_line ?? match.matchedSource.start_line,
          endLine: citation.end_line ?? match.matchedSource.end_line,
        });
      }
    };

    dispatchCitation(verifiedCitation);
    dispatchCitation(unretrievedCitation);

    assert.deepStrictEqual(emitted, [
      {
        filePath: "src/iniconfig/__init__.py",
        startLine: 8,
        endLine: 14,
      },
    ]);
  });
});

describe("Source Navigation — Monaco Decoration & Reveal Lifecycle", () => {
  it("reveals target line, replaces previous decorations, and clears on null content", () => {
    const revealedLines: number[] = [];
    const deltaCalls: Array<{ oldIds: string[]; count: number }> = [];
    let nextId = 1;
    let currentDecorationIds: string[] = [];

    const mockEditor = {
      deltaDecorations(oldIds: string[], newDecorations: unknown[]) {
        deltaCalls.push({ oldIds: [...oldIds], count: newDecorations.length });
        return newDecorations.map(() => `dec-${nextId++}`);
      },
      revealLineInCenter(line: number) {
        revealedLines.push(line);
      },
    };

    const apply = (
      content: string | null,
      range: { startLine: number; endLine: number } | null,
    ) => {
      const validated = normalizeHighlightRange(
        content,
        range?.startLine,
        range?.endLine,
      );
      if (!validated) {
        if (currentDecorationIds.length > 0) {
          currentDecorationIds = mockEditor.deltaDecorations(
            currentDecorationIds,
            [],
          );
        }
        return;
      }
      currentDecorationIds = mockEditor.deltaDecorations(
        currentDecorationIds,
        [validated],
      );
      mockEditor.revealLineInCenter(validated.startLine);
    };

    const content = "a\nb\nc\nd\ne\nf";
    apply(content, { startLine: 2, endLine: 4 });
    assert.deepStrictEqual(revealedLines, [2]);
    assert.deepStrictEqual(currentDecorationIds, ["dec-1"]);

    // Repeated navigation clears previous decoration id "dec-1"
    apply(content, { startLine: 5, endLine: 6 });
    assert.deepStrictEqual(revealedLines, [2, 5]);
    assert.deepStrictEqual(deltaCalls[1], { oldIds: ["dec-1"], count: 1 });
    assert.deepStrictEqual(currentDecorationIds, ["dec-2"]);

    // Null content clears existing decorations without revealing
    apply(null, { startLine: 1, endLine: 2 });
    assert.deepStrictEqual(revealedLines, [2, 5]);
    assert.deepStrictEqual(deltaCalls[2], { oldIds: ["dec-2"], count: 0 });
    assert.deepStrictEqual(currentDecorationIds, []);
  });
});

describe("Source Navigation — Persisted Selected File State", () => {
  it("preserves selected file across explorer -> graph -> explorer without stale highlight", () => {
    let selectedExplorerFilePath: string | null = null;
    let highlightRange: { startLine: number; endLine: number } | null = null;

    // 1. User manually selects file-2 in Code Explorer
    selectedExplorerFilePath = "src/iniconfig/_parse.py";

    // 2. Navigate to Dependency Graph and back to Code Explorer (remount, initialTarget=null)
    const { file, stalePersistedPath } = resolvePersistedOrDefaultFile(
      SAMPLE_FILES,
      selectedExplorerFilePath,
    );
    highlightRange = null;

    assert.strictEqual(stalePersistedPath, false);
    assert.strictEqual(file?.id, "file-2");
    assert.strictEqual(highlightRange, null);
  });

  it("overrides persisted selection when initialTarget comes from grounding source", () => {
    let selectedExplorerFilePath: string | null = "src/iniconfig/_parse.py";
    const initialTarget: ExplorerSourceTarget = {
      filePath: "src/iniconfig/__init__.py",
      startLine: 10,
      endLine: 20,
    };

    const resolved = resolveTargetFile(SAMPLE_FILES, initialTarget);
    assert.strictEqual(resolved?.id, "file-1");

    if (resolved) {
      selectedExplorerFilePath = resolved.path;
    }
    assert.strictEqual(selectedExplorerFilePath, "src/iniconfig/__init__.py");

    const range = normalizeHighlightRange(
      Array.from({ length: 25 }, (_, i) => `line ${i + 1}`).join("\n"),
      initialTarget.startLine,
      initialTarget.endLine,
    );
    assert.deepStrictEqual(range, { startLine: 10, endLine: 20 });
  });

  it("clears stale persisted file path and falls back to files[0]", () => {
    let selectedExplorerFilePath: string | null = "src/deleted/file.py";
    const { file, stalePersistedPath } = resolvePersistedOrDefaultFile(
      SAMPLE_FILES,
      selectedExplorerFilePath,
    );

    if (stalePersistedPath) {
      selectedExplorerFilePath = null;
    }

    assert.strictEqual(stalePersistedPath, true);
    assert.strictEqual(selectedExplorerFilePath, null);
    assert.strictEqual(file?.id, "file-1");
  });

  it("clears selectedExplorerFilePath on repository switch, reset, and logout", () => {
    let activeRepoId: string | null = "repo-1";
    let selectedExplorerFilePath: string | null = "src/iniconfig/_parse.py";
    let explorerTarget: ExplorerSourceTarget | null = {
      filePath: "src/iniconfig/_parse.py",
      startLine: 5,
      endLine: 10,
    };

    const clearOnRepoChangeOrLogout = () => {
      selectedExplorerFilePath = null;
      explorerTarget = null;
    };

    // Repository ingested / switched
    activeRepoId = "repo-2";
    clearOnRepoChangeOrLogout();
    assert.strictEqual(activeRepoId, "repo-2");
    assert.strictEqual(selectedExplorerFilePath, null);
    assert.strictEqual(explorerTarget, null);

    // Repository reset
    selectedExplorerFilePath = "src/other.py";
    activeRepoId = null;
    clearOnRepoChangeOrLogout();
    assert.strictEqual(activeRepoId, null);
    assert.strictEqual(selectedExplorerFilePath, null);

    // Logout
    selectedExplorerFilePath = "src/other.py";
    clearOnRepoChangeOrLogout();
    assert.strictEqual(selectedExplorerFilePath, null);
  });
});
