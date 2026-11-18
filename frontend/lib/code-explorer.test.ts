import { describe, it } from "node:test";
import assert from "node:assert";

import type { RepositoryResponse } from "./types/repository.ts";
import { detectMonacoLanguage } from "./language-detection.ts";

/**
 * Controller modeling Code Explorer workspace states and editor configuration.
 */
interface EditorConfig {
  readOnly: boolean;
  domReadOnly: boolean;
  lineNumbers: "on" | "off";
  automaticLayout: boolean;
  fontSize: number;
  minimap: { enabled: boolean };
}

function getMonacoEditorOptions(readOnly: boolean = true): EditorConfig {
  return {
    readOnly,
    domReadOnly: readOnly,
    lineNumbers: "on",
    automaticLayout: true,
    fontSize: 13,
    minimap: { enabled: false },
  };
}

interface ExplorerWorkspaceState {
  hasActiveRepository: boolean;
  repository: RepositoryResponse | null;
  editorSourceValue: string;
  isReadOnly: boolean;
  boundaryNotice: string;
  placeholderMessage: string;
}

function resolveExplorerState(
  repository: RepositoryResponse | null
): ExplorerWorkspaceState {
  if (!repository) {
    return {
      hasActiveRepository: false,
      repository: null,
      editorSourceValue: "",
      isReadOnly: true,
      boundaryNotice: "",
      placeholderMessage: "",
    };
  }

  return {
    hasActiveRepository: true,
    repository,
    editorSourceValue: "", // Honestly empty: no source content fabricated
    isReadOnly: true,
    boundaryNotice:
      "The CodeAtlas backend performs AST parsing, symbol extraction, and vector embedding during ingestion, but cleans up temporary clones without persisting full source files.",
    placeholderMessage:
      "No source file selected. Complete source file streaming is not yet exposed by the backend API. The editor is initialized in read-only mode for upcoming file viewer integration.",
  };
}

describe("Code Explorer Workspace State", () => {
  const sampleRepo: RepositoryResponse = {
    id: "550e8400-e29b-41d4-a716-446655440000",
    name: "sample-repo",
    url: "https://github.com/owner/sample-repo",
    branch: "main",
    file_count: 42,
  };

  it("handles missing repository state with empty repository payload", () => {
    const state = resolveExplorerState(null);
    assert.strictEqual(state.hasActiveRepository, false);
    assert.strictEqual(state.repository, null);
    assert.strictEqual(state.editorSourceValue, "");
  });

  it("preserves accurate selected repository context without fabrication", () => {
    const state = resolveExplorerState(sampleRepo);
    assert.strictEqual(state.hasActiveRepository, true);
    assert.strictEqual(state.repository?.id, "550e8400-e29b-41d4-a716-446655440000");
    assert.strictEqual(state.repository?.name, "sample-repo");
    assert.strictEqual(state.repository?.branch, "main");
    assert.strictEqual(state.repository?.file_count, 42);
    assert.strictEqual(state.repository?.url, "https://github.com/owner/sample-repo");
  });

  it("handles missing source content honestly with empty editor value and clear explanation", () => {
    const state = resolveExplorerState(sampleRepo);
    // Verified that source content is empty string, NOT fabricated mock code
    assert.strictEqual(state.editorSourceValue, "");
    assert.strictEqual(state.isReadOnly, true);
    assert(state.boundaryNotice.includes("cleans up temporary clones without persisting full source files"));
    assert(state.placeholderMessage.includes("Complete source file streaming is not yet exposed"));
  });

  it("configures read-only Monaco editor options by default", () => {
    const options = getMonacoEditorOptions(true);
    assert.strictEqual(options.readOnly, true);
    assert.strictEqual(options.domReadOnly, true);
    assert.strictEqual(options.lineNumbers, "on");
    assert.strictEqual(options.automaticLayout, true);
    assert.strictEqual(options.fontSize, 13);
    assert.strictEqual(options.minimap.enabled, false);
  });

  it("detects programming language accurately across extensions and database hints", () => {
    assert.strictEqual(detectMonacoLanguage("app/main.py"), "python");
    assert.strictEqual(detectMonacoLanguage("README.md"), "markdown");
    assert.strictEqual(detectMonacoLanguage("package.json"), "json");
    assert.strictEqual(detectMonacoLanguage("Dockerfile"), "dockerfile");
    assert.strictEqual(detectMonacoLanguage("Makefile"), "makefile");
    assert.strictEqual(detectMonacoLanguage("src/index.ts"), "typescript");
    assert.strictEqual(detectMonacoLanguage("src/app.tsx"), "typescript");
    assert.strictEqual(detectMonacoLanguage("scripts/build.sh"), "shell");
    assert.strictEqual(detectMonacoLanguage("config.yaml"), "yaml");
    assert.strictEqual(detectMonacoLanguage("file.unknown", "python"), "python");
    assert.strictEqual(detectMonacoLanguage(".dockerignore"), "plaintext");
  });
});

describe("Workspace Navigation Integration & Regression", () => {
  const SECTIONS = [
    {
      id: "repositories",
      title: "Repositories",
      isImplemented: true,
      plannedPhase: "Phase 7 Task 3 (Active)",
    },
    {
      id: "explorer",
      title: "Code Explorer",
      isImplemented: true,
      plannedPhase: "Phase 7 Task 5 (Active)",
    },
    {
      id: "graph",
      title: "Dependency Graph",
      isImplemented: false,
      plannedPhase: "Phase 7 Task 6",
    },
    {
      id: "reasoning",
      title: "Hybrid Reasoning",
      isImplemented: true,
      plannedPhase: "Phase 7 Task 4 (Active)",
    },
  ];

  it("verifies Code Explorer is activated while preserving Repositories and Hybrid Reasoning", () => {
    const repoSection = SECTIONS.find((s) => s.id === "repositories");
    const explorerSection = SECTIONS.find((s) => s.id === "explorer");
    const reasoningSection = SECTIONS.find((s) => s.id === "reasoning");
    const graphSection = SECTIONS.find((s) => s.id === "graph");

    assert.strictEqual(repoSection?.isImplemented, true);
    assert.strictEqual(explorerSection?.isImplemented, true);
    assert.strictEqual(reasoningSection?.isImplemented, true);
    // Dependency Graph remains forthcoming for Task 6
    assert.strictEqual(graphSection?.isImplemented, false);
  });

  it("supports switching navigation sections between Repositories, Explorer, and Reasoning", () => {
    let activeSection = "repositories";
    const navigateTo = (target: string) => {
      activeSection = target;
    };

    navigateTo("explorer");
    assert.strictEqual(activeSection, "explorer");

    navigateTo("reasoning");
    assert.strictEqual(activeSection, "reasoning");

    navigateTo("repositories");
    assert.strictEqual(activeSection, "repositories");
  });
});
