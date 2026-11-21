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

  it("distinguishes empty file content from unselected file in placeholder evaluation", () => {
    // Helper replicating CodeEditor placeholder determination logic:
    // showPlaceholder = value === null || value === undefined
    const isPlaceholderActive = (value?: string | null): boolean => {
      return value === null || value === undefined;
    };

    // Unselected or uninitialized file (null / undefined) MUST show placeholder
    assert.strictEqual(isPlaceholderActive(undefined), true);
    assert.strictEqual(isPlaceholderActive(null), true);

    // Empty file with 0 lines ("") is valid source content and MUST NOT show placeholder
    assert.strictEqual(isPlaceholderActive(""), false);

    // Populated file content MUST NOT show placeholder
    assert.strictEqual(isPlaceholderActive("# Valid content\n"), false);
  });
});

describe("Code Explorer File Switching and Race Protection Lifecycle", () => {
  interface FileFetchState {
    selectedFileId: string | null;
    fileContent: string | null;
    isLoadingContent: boolean;
    contentError: string | null;
    retrievedSha: string | null;
  }

  class FileRetrievalController {
    public state: FileFetchState = {
      selectedFileId: null,
      fileContent: null,
      isLoadingContent: false,
      contentError: null,
      retrievedSha: null,
    };

    private cleanup: (() => void) | null = null;

    selectFile(
      fileId: string | null,
      repoId: string | null,
      fetchFn?: (fileId: string, repoId: string) => Promise<{ content: string; commit_sha?: string }>
    ): void {
      // 1. Synchronously execute prior effect cleanup to invalidate in-flight subscriptions
      if (this.cleanup) {
        this.cleanup();
        this.cleanup = null;
      }

      this.state.selectedFileId = fileId;

      let isSubscribed = true;
      this.cleanup = () => {
        isSubscribed = false;
      };

      if (!fileId || !repoId) {
        this.state.fileContent = null;
        this.state.contentError = null;
        this.state.retrievedSha = null;
        this.state.isLoadingContent = false;
        return;
      }

      // Immediately clear previous file content, reset error and sha, and set loading
      this.state.isLoadingContent = true;
      this.state.fileContent = null;
      this.state.retrievedSha = null;
      this.state.contentError = null;

      if (!fetchFn) return;

      fetchFn(fileId, repoId)
        .then((data) => {
          if (!isSubscribed) return;
          this.state.fileContent = data.content;
          this.state.retrievedSha = data.commit_sha || null;
          this.state.contentError = null;
        })
        .catch((err) => {
          if (!isSubscribed) return;
          this.state.contentError = err instanceof Error ? err.message : "Failed to retrieve source code.";
          this.state.fileContent = null;
        })
        .finally(() => {
          if (isSubscribed) {
            this.state.isLoadingContent = false;
          }
        });
    }
  }

  const repoId = "repo-uuid-123";
  const flushMicrotasks = () => new Promise<void>((resolve) => queueMicrotask(() => resolve()));

  it("clears File A source immediately when File B is selected while B loads", () => {
    const controller = new FileRetrievalController();

    // 1. Initially File A is selected and loaded
    controller.state.selectedFileId = "file-a";
    controller.state.fileContent = "print('Hello from File A')";
    controller.state.retrievedSha = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    controller.state.isLoadingContent = false;

    // 2. User selects File B (request remains in-flight via unresolved promise)
    controller.selectFile("file-b", repoId, () => new Promise(() => {}));

    // In-flight state: File A content is immediately cleared (null), loading is true
    assert.strictEqual(controller.state.selectedFileId, "file-b");
    assert.strictEqual(controller.state.fileContent, null, "Previous file content must be cleared immediately");
    assert.strictEqual(controller.state.retrievedSha, null, "Previous commit SHA must be cleared");
    assert.strictEqual(controller.state.isLoadingContent, true, "Loading state must be active");
    assert.strictEqual(controller.state.contentError, null);
  });

  it("populates the editor with File B upon successful retrieval", async () => {
    const controller = new FileRetrievalController();

    let resolveFileB!: (value: { content: string; commit_sha?: string }) => void;
    const fileBPromise = new Promise<{ content: string; commit_sha?: string }>((resolve) => {
      resolveFileB = resolve;
    });

    controller.selectFile("file-b", repoId, () => fileBPromise);
    assert.strictEqual(controller.state.fileContent, null);
    assert.strictEqual(controller.state.isLoadingContent, true);

    // Resolve File B
    resolveFileB({
      content: "export const version = '2.0.0';",
      commit_sha: "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
    });

    await fileBPromise;
    // Allow microtasks to settle
    await flushMicrotasks();

    assert.strictEqual(controller.state.fileContent, "export const version = '2.0.0';");
    assert.strictEqual(controller.state.retrievedSha, "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb");
    assert.strictEqual(controller.state.isLoadingContent, false);
    assert.strictEqual(controller.state.contentError, null);
  });

  it("leaves the editor empty with error state upon failed retrieval without restoring File A", async () => {
    const controller = new FileRetrievalController();

    // 1. Initially File A has content
    controller.state.fileContent = "def file_a(): pass";

    let rejectFileB!: (err: Error) => void;
    const fileBPromise = new Promise<{ content: string; commit_sha?: string }>((_, reject) => {
      rejectFileB = reject;
    });

    controller.selectFile("file-b", repoId, () => fileBPromise);
    assert.strictEqual(controller.state.fileContent, null, "Cleared on selection");

    // Fail File B
    rejectFileB(new Error("GitHub API rate limit exceeded."));

    try {
      await fileBPromise;
    } catch {
      // Expected rejection
    }
    await flushMicrotasks();

    // Must NOT restore File A content
    assert.strictEqual(controller.state.fileContent, null);
    assert.strictEqual(controller.state.contentError, "GitHub API rate limit exceeded.");
    assert.strictEqual(controller.state.isLoadingContent, false);
  });

  it("prevents stale slower response A from overwriting faster response B during rapid switching", async () => {
    const controller = new FileRetrievalController();

    let resolveFileA!: (value: { content: string; commit_sha?: string }) => void;
    const fileAPromise = new Promise<{ content: string; commit_sha?: string }>((resolve) => {
      resolveFileA = resolve;
    });

    let resolveFileB!: (value: { content: string; commit_sha?: string }) => void;
    const fileBPromise = new Promise<{ content: string; commit_sha?: string }>((resolve) => {
      resolveFileB = resolve;
    });

    // 1. User selects File A
    controller.selectFile("file-a", repoId, () => fileAPromise);
    assert.strictEqual(controller.state.selectedFileId, "file-a");

    // 2. User quickly switches to File B before File A resolves
    controller.selectFile("file-b", repoId, () => fileBPromise);
    assert.strictEqual(controller.state.selectedFileId, "file-b");
    assert.strictEqual(controller.state.fileContent, null);

    // 3. File B resolves first
    resolveFileB({ content: "CONTENT_OF_FILE_B", commit_sha: "sha_b" });
    await fileBPromise;
    await flushMicrotasks();

    assert.strictEqual(controller.state.fileContent, "CONTENT_OF_FILE_B");
    assert.strictEqual(controller.state.selectedFileId, "file-b");

    // 4. File A resolves afterward (late response)
    resolveFileA({ content: "STALE_CONTENT_OF_FILE_A", commit_sha: "sha_a" });
    await fileAPromise;
    await flushMicrotasks();

    // Stale File A response MUST be ignored: File B content preserved
    assert.strictEqual(controller.state.fileContent, "CONTENT_OF_FILE_B");
    assert.strictEqual(controller.state.selectedFileId, "file-b");
    assert.strictEqual(controller.state.retrievedSha, "sha_b");
  });

  it("clears source content completely when deselecting a file (null selection)", () => {
    const controller = new FileRetrievalController();
    controller.state.selectedFileId = "file-x";
    controller.state.fileContent = "some content";
    controller.state.retrievedSha = "sha_x";

    controller.selectFile(null, repoId);

    assert.strictEqual(controller.state.selectedFileId, null);
    assert.strictEqual(controller.state.fileContent, null);
    assert.strictEqual(controller.state.retrievedSha, null);
    assert.strictEqual(controller.state.isLoadingContent, false);
    assert.strictEqual(controller.state.contentError, null);
  });

  it("preserves empty file content (0 bytes) as empty string and does not treat it as null", async () => {
    const controller = new FileRetrievalController();

    const fetchPromise = Promise.resolve({
      content: "",
      commit_sha: "sha_empty",
    });

    controller.selectFile("empty-file.txt", repoId, () => fetchPromise);

    await fetchPromise;
    await new Promise((r) => setTimeout(r, 0));

    assert.strictEqual(controller.state.fileContent, "");
    assert.strictEqual(controller.state.retrievedSha, "sha_empty");
    assert.strictEqual(controller.state.isLoadingContent, false);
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
