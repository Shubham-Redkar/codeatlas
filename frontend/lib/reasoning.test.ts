import { describe, it } from "node:test";
import assert from "node:assert";

import { ApiClientError } from "./api/client.ts";
import { matchCitationToSource } from "./citation-matching.ts";
import type {
  CodeQueryRequest,
  CodeQueryResponse,
  RetrievedSourceResponse,
  ValidatedCitationResponse,
} from "./types/reasoning.ts";

/**
 * Controller modeling the submission state machine and validation of ReasoningInterface.
 */
class ReasoningController {
  private readonly queryFn: (
    repoId: string,
    req: CodeQueryRequest
  ) => Promise<CodeQueryResponse>;

  public isQuerying = false;
  public queryError: string | null = null;
  public limitError: string | null = null;
  public apiError: string | null = null;
  public apiErrorCode: string | null = null;
  public response: CodeQueryResponse | null = null;

  constructor(
    queryFn: (repoId: string, req: CodeQueryRequest) => Promise<CodeQueryResponse>
  ) {
    this.queryFn = queryFn;
  }

  async submit(
    repositoryId: string | null,
    query: string,
    limit: number = 10
  ): Promise<boolean> {
    if (!repositoryId) {
      this.apiError = "Please select or ingest a repository before querying.";
      return false;
    }

    if (this.isQuerying) {
      return false; // Prevent duplicate submission
    }

    const trimmedQuery = query.trim();
    if (!trimmedQuery) {
      this.queryError = "Please enter a question about the repository.";
      return false;
    }

    if (limit < 1 || limit > 100) {
      this.limitError = "Retrieval limit must be between 1 and 100.";
      return false;
    }

    this.queryError = null;
    this.limitError = null;
    this.apiError = null;
    this.apiErrorCode = null;
    this.isQuerying = true;

    try {
      this.response = await this.queryFn(repositoryId, {
        query: trimmedQuery,
        limit,
      });
      return true;
    } catch (err: unknown) {
      if (err instanceof ApiClientError) {
        this.apiError = err.message;
        this.apiErrorCode = err.code || null;
      } else if (err instanceof Error) {
        this.apiError = err.message;
      } else {
        this.apiError = "Failed to query the repository.";
      }
      return false;
    } finally {
      this.isQuerying = false;
    }
  }
}

describe("Citation Matching Logic", () => {
  const sampleSources: RetrievedSourceResponse[] = [
    {
      file_path: "src/auth/service.py",
      start_line: 10,
      end_line: 50,
      language: "python",
      symbol_name: "authenticate",
      symbol_kind: "function",
      parent_name: "AuthService",
      score: 0.95,
      rrf_score: 0.8,
      rerank_score: 0.15,
      vector_rank: 1,
      graph_rank: 1,
      vector_distance: 0.1,
      graph_depth: 0,
      graph_direction: null,
    },
    {
      file_path: "src/auth/service.py",
      start_line: 60,
      end_line: 100,
      language: "python",
      symbol_name: "verify_token",
      symbol_kind: "function",
      parent_name: "AuthService",
      score: 0.85,
      rrf_score: 0.7,
      rerank_score: null,
      vector_rank: 2,
      graph_rank: 2,
      vector_distance: 0.2,
      graph_depth: 1,
      graph_direction: "outgoing",
    },
    {
      file_path: "src/models/user.py",
      start_line: 1,
      end_line: 30,
      language: "python",
      symbol_name: "User",
      symbol_kind: "class",
      parent_name: null,
      score: 0.75,
      rrf_score: 0.6,
      rerank_score: null,
      vector_rank: 3,
      graph_rank: null,
      vector_distance: 0.3,
      graph_depth: null,
      graph_direction: null,
    },
  ];

  it("matches a verified citation unambiguously within source bounds", () => {
    const citation: ValidatedCitationResponse = {
      raw_text: "`src/auth/service.py:15-30`",
      file_path: "src/auth/service.py",
      start_line: 15,
      end_line: 30,
      status: "verified",
      matched_source_path: "src/auth/service.py",
    };

    const match = matchCitationToSource(citation, sampleSources);
    assert.strictEqual(match.matchedSourceIndex, 0);
    assert.strictEqual(match.matchedSource?.symbol_name, "authenticate");
    assert.strictEqual(match.isAmbiguous, false);
    assert(match.explanation.includes("Verified within retrieved evidence chunk"));
  });

  it("handles out_of_bounds citations without claiming code does not exist", () => {
    const citation: ValidatedCitationResponse = {
      raw_text: "`src/models/user.py:50-70`",
      file_path: "src/models/user.py",
      start_line: 50,
      end_line: 70,
      status: "out_of_bounds",
      matched_source_path: "src/models/user.py",
    };

    const match = matchCitationToSource(citation, sampleSources);
    assert.strictEqual(match.matchedSourceIndex, 2);
    assert.strictEqual(match.isAmbiguous, false);
    assert(match.explanation.includes("cited lines fall outside this window"));
  });

  it("handles unretrieved_file citations with null matchedSource", () => {
    const citation: ValidatedCitationResponse = {
      raw_text: "`src/config/settings.py:1-10`",
      file_path: "src/config/settings.py",
      start_line: 1,
      end_line: 10,
      status: "unretrieved_file",
      matched_source_path: null,
    };

    const match = matchCitationToSource(citation, sampleSources);
    assert.strictEqual(match.matchedSource, null);
    assert.strictEqual(match.matchedSourceIndex, -1);
    assert.strictEqual(match.isAmbiguous, false);
    assert(match.explanation.includes("not among the retrieved context sources"));
  });

  it("handles malformed citations safely", () => {
    const citation: ValidatedCitationResponse = {
      raw_text: "`src/auth/service.py:50-10`",
      file_path: "src/auth/service.py",
      start_line: 50,
      end_line: 10,
      status: "malformed",
      matched_source_path: null,
    };

    const match = matchCitationToSource(citation, sampleSources);
    assert.strictEqual(match.matchedSource, null);
    assert.strictEqual(match.matchedSourceIndex, -1);
    assert.strictEqual(match.isAmbiguous, false);
    assert(match.explanation.includes("malformed"));
  });

  it("flags ambiguous matches when multiple chunks match without exact line bounds", () => {
    const citation: ValidatedCitationResponse = {
      raw_text: "`src/auth/service.py`",
      file_path: "src/auth/service.py",
      start_line: null,
      end_line: null,
      status: "verified",
      matched_source_path: "src/auth/service.py",
    };

    const match = matchCitationToSource(citation, sampleSources);
    assert.strictEqual(match.matchedSourceIndex, 0);
    assert.strictEqual(match.isAmbiguous, true);
    assert(match.explanation.includes("ambiguous"));
  });

  it("handles citations where file was not retrieved at all", () => {
    const citation: ValidatedCitationResponse = {
      raw_text: "`src/unknown.py:1-5`",
      file_path: "src/unknown.py",
      start_line: 1,
      end_line: 5,
      status: "out_of_bounds",
      matched_source_path: "src/unknown.py",
    };

    const match = matchCitationToSource(citation, sampleSources);
    assert.strictEqual(match.matchedSource, null);
    assert.strictEqual(match.matchedSourceIndex, -1);
    assert.strictEqual(match.isAmbiguous, false);
    assert(match.explanation.includes("No displayed retrieved source chunk matches"));
  });
});

describe("Reasoning Interface Workflow", () => {
  it("rejects submission when no repository is selected", async () => {
    let called = false;
    const controller = new ReasoningController(async () => {
      called = true;
      throw new Error("Should not be called");
    });

    const success = await controller.submit(null, "Where is auth handled?");
    assert.strictEqual(success, false);
    assert.strictEqual(called, false);
    assert(controller.apiError?.includes("select or ingest a repository"));
  });

  it("rejects empty or whitespace-only questions", async () => {
    let called = false;
    const controller = new ReasoningController(async () => {
      called = true;
      throw new Error("Should not be called");
    });

    const success = await controller.submit("repo-1", "   ");
    assert.strictEqual(success, false);
    assert.strictEqual(called, false);
    assert(controller.queryError?.includes("enter a question"));
  });

  it("rejects invalid retrieval limits outside 1-100", async () => {
    let called = false;
    const controller = new ReasoningController(async () => {
      called = true;
      throw new Error("Should not be called");
    });

    const success = await controller.submit("repo-1", "What is the entry point?", 150);
    assert.strictEqual(success, false);
    assert.strictEqual(called, false);
    assert(controller.limitError?.includes("between 1 and 100"));
  });

  it("successfully submits query and preserves source ordering", async () => {
    const mockResponse: CodeQueryResponse = {
      answer: "Authentication is handled in `src/auth/service.py:10-50`.",
      sources: [
        {
          file_path: "src/auth/service.py",
          start_line: 10,
          end_line: 50,
          language: "python",
          symbol_name: "authenticate",
          symbol_kind: "function",
          parent_name: null,
          score: 0.9,
          rrf_score: 0.8,
          rerank_score: 0.1,
          vector_rank: 1,
          graph_rank: 1,
          vector_distance: 0.1,
          graph_depth: 0,
          graph_direction: null,
        },
        {
          file_path: "src/models/user.py",
          start_line: 1,
          end_line: 25,
          language: "python",
          symbol_name: "User",
          symbol_kind: "class",
          parent_name: null,
          score: 0.7,
          rrf_score: 0.6,
          rerank_score: null,
          vector_rank: 2,
          graph_rank: null,
          vector_distance: 0.3,
          graph_depth: null,
          graph_direction: null,
        },
      ],
      citations: [
        {
          raw_text: "`src/auth/service.py:10-50`",
          file_path: "src/auth/service.py",
          start_line: 10,
          end_line: 50,
          status: "verified",
          matched_source_path: "src/auth/service.py",
        },
      ],
    };

    const controller = new ReasoningController(async (repoId, req) => {
      assert.strictEqual(repoId, "repo-123");
      assert.strictEqual(req.query, "Where is authentication?");
      assert.strictEqual(req.limit, 10);
      return mockResponse;
    });

    const success = await controller.submit("repo-123", "Where is authentication?", 10);
    assert.strictEqual(success, true);
    assert.strictEqual(controller.isQuerying, false);
    assert.deepStrictEqual(controller.response, mockResponse);
    // Verify source ordering is preserved exactly
    assert.strictEqual(controller.response.sources[0].file_path, "src/auth/service.py");
    assert.strictEqual(controller.response.sources[1].file_path, "src/models/user.py");
  });

  it("blocks duplicate submissions while query is in flight", async () => {
    let callCount = 0;
    let resolveFirstCall: (value: CodeQueryResponse) => void;

    const firstPromise = new Promise<CodeQueryResponse>((resolve) => {
      resolveFirstCall = resolve;
    });

    const controller = new ReasoningController(async () => {
      callCount++;
      return firstPromise;
    });

    const firstSubmission = controller.submit("repo-1", "How does auth work?");
    assert.strictEqual(controller.isQuerying, true);

    // Second submission while first is still pending
    const secondSubmission = controller.submit("repo-1", "How does auth work?");
    const secondResult = await secondSubmission;

    assert.strictEqual(secondResult, false);
    assert.strictEqual(callCount, 1);

    resolveFirstCall!({
      answer: "Auth answer",
      sources: [],
      citations: [],
    });

    const firstResult = await firstSubmission;
    assert.strictEqual(firstResult, true);
    assert.strictEqual(controller.isQuerying, false);
  });

  it("handles ApiClientError with code and safe message", async () => {
    const controller = new ReasoningController(async () => {
      throw new ApiClientError(503, "The AI reasoning service is currently unavailable.", {
        code: "SERVICE_UNAVAILABLE",
      });
    });

    const success = await controller.submit("repo-1", "Explain the architecture");
    assert.strictEqual(success, false);
    assert.strictEqual(controller.apiError, "The AI reasoning service is currently unavailable.");
    assert.strictEqual(controller.apiErrorCode, "SERVICE_UNAVAILABLE");
  });

  it("handles network error gracefully without crashing", async () => {
    const controller = new ReasoningController(async () => {
      throw new TypeError("Failed to fetch");
    });

    const success = await controller.submit("repo-1", "Explain the architecture");
    assert.strictEqual(success, false);
    assert.strictEqual(controller.apiError, "Failed to fetch");
  });

  it("handles empty sources and citations gracefully", async () => {
    const emptyResponse: CodeQueryResponse = {
      answer: "No relevant code found in the repository.",
      sources: [],
      citations: [],
    };

    const controller = new ReasoningController(async () => emptyResponse);
    const success = await controller.submit("repo-1", "Where is Kubernetes config?");
    assert.strictEqual(success, true);
    assert.strictEqual(controller.response?.sources.length, 0);
    assert.strictEqual(controller.response?.citations.length, 0);
  });
});
