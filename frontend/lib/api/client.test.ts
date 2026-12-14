import { afterEach, describe, it } from "node:test";
import assert from "node:assert";

import {
  ApiClientError,
  createRepository,
  getFileDependencies,
  getHealth,
  getReadiness,
  getRepositoryFileContent,
  getRepositoryFiles,
  getRootServiceInfo,
  isNonRetryableAuthOrAccountPath,
  queryRepository,
} from "./client.ts";

describe("API Client", () => {
  const originalFetch = globalThis.fetch;

  let lastUrl: string | URL | Request = "";
  let lastOptions: RequestInit | undefined = undefined;

  afterEach(() => {
    globalThis.fetch = originalFetch;
    lastUrl = "";
    lastOptions = undefined;
  });

  function mockFetchSuccess(data: unknown, status = 200, statusText = "OK") {
    globalThis.fetch = (async (input: string | URL | Request, init?: RequestInit) => {
      lastUrl = input;
      lastOptions = init;
      return new Response(JSON.stringify(data), {
        status,
        statusText,
        headers: { "Content-Type": "application/json" },
      });
    }) as typeof fetch;
  }

  function mockFetchError(
    body: string,
    status: number,
    statusText = "Error",
    contentType = "application/json"
  ) {
    globalThis.fetch = (async (input: string | URL | Request, init?: RequestInit) => {
      lastUrl = input;
      lastOptions = init;
      return new Response(body, {
        status,
        statusText,
        headers: { "Content-Type": contentType },
      });
    }) as typeof fetch;
  }

  // 1. Successful JSON response parsing
  it("parses successful JSON response correctly", async () => {
    const mockData = {
      service: "CodeAtlas API",
      message: "API is live and ready to serve requests",
      status: "operational",
    };
    mockFetchSuccess(mockData);

    const result = await getRootServiceInfo();
    assert.deepStrictEqual(result, mockData);
  });

  // 2. Correct endpoint paths and HTTP methods
  it("uses correct endpoint paths and HTTP methods for all endpoints", async () => {
    // GET /
    mockFetchSuccess({ service: "CodeAtlas API", message: "ready", status: "operational" });
    await getRootServiceInfo();
    assert.strictEqual(lastUrl, "/api/backend/");
    assert.strictEqual(lastOptions?.method, "GET");

    // GET /health
    mockFetchSuccess({ status: "healthy" });
    await getHealth();
    assert.strictEqual(lastUrl, "/api/backend/health");
    assert.strictEqual(lastOptions?.method, "GET");

    // GET /health/ready
    mockFetchSuccess({ status: "ready" });
    await getReadiness();
    assert.strictEqual(lastUrl, "/api/backend/health/ready");
    assert.strictEqual(lastOptions?.method, "GET");

    // POST /api/v1/repositories
    mockFetchSuccess({
      id: "repo-123",
      name: "test-repo",
      url: "https://github.com/example/repo",
      branch: "main",
      file_count: 42,
    });
    await createRepository({ url: "https://github.com/example/repo", branch: "main" });
    assert.strictEqual(lastUrl, "/api/backend/api/v1/repositories");
    assert.strictEqual(lastOptions?.method, "POST");

    // GET /api/v1/repositories/{repository_id}/files
    mockFetchSuccess([
      { id: "file-123", path: "src/main.py", language: "python", size_bytes: 100 },
    ]);
    await getRepositoryFiles("repo-123");
    assert.strictEqual(lastUrl, "/api/backend/api/v1/repositories/repo-123/files");
    assert.strictEqual(lastOptions?.method, "GET");

    // GET /api/v1/repositories/files/{file_id}/dependencies
    mockFetchSuccess({
      file_id: "file-123",
      path: "src/main.py",
      dependencies: [],
      transitive_dependencies: [],
      dependents: [],
      transitive_dependents: [],
    });
    await getFileDependencies("file-123");
    assert.strictEqual(lastUrl, "/api/backend/api/v1/repositories/files/file-123/dependencies");
    assert.strictEqual(lastOptions?.method, "GET");

    // GET /api/v1/repositories/files/{file_id}/content
    mockFetchSuccess({
      file_id: "file-123",
      repository_id: "repo-123",
      path: "src/main.py",
      language: "python",
      size_bytes: 100,
      content: "print('hello')",
      encoding: "utf-8",
      commit_sha: "abcd123",
    });
    await getRepositoryFileContent("file-123");
    assert.strictEqual(lastUrl, "/api/backend/api/v1/repositories/files/file-123/content");
    assert.strictEqual(lastOptions?.method, "GET");

    // POST /api/v1/repositories/{repository_id}/query
    mockFetchSuccess({
      answer: "Test answer",
      sources: [],
      citations: [],
    });
    await queryRepository("repo-456", { query: "How does auth work?" });
    assert.strictEqual(lastUrl, "/api/backend/api/v1/repositories/repo-456/query");
    assert.strictEqual(lastOptions?.method, "POST");
  });

  // 3. JSON request body serialization and headers
  it("serializes JSON request body and sets Content-Type header", async () => {
    mockFetchSuccess({ id: "1", name: "r", url: "https://x.com", branch: "main", file_count: 0 });
    const payload = { url: "https://github.com/example/repo", branch: "main" };

    await createRepository(payload);

    assert.strictEqual(lastOptions?.body, JSON.stringify(payload));
    const headers = new Headers(lastOptions?.headers);
    assert.strictEqual(headers.get("Content-Type"), "application/json");
  });

  // 4. Non-2xx response handling
  it("throws ApiClientError with correct status code on non-2xx response", async () => {
    mockFetchError(JSON.stringify({ detail: "Not found" }), 404, "Not Found");

    await assert.rejects(
      async () => {
        await getFileDependencies("missing-file-id");
      },
      (err: unknown) => {
        assert(err instanceof ApiClientError);
        assert.strictEqual(err.status, 404);
        assert.strictEqual(err.message, "Not found");
        return true;
      }
    );
  });

  // 5. Error response with JSON detail and code
  it("extracts detail and code from JSON error response", async () => {
    mockFetchError(
      JSON.stringify({
        detail: "The AI reasoning service is currently unavailable.",
        code: "SERVICE_UNAVAILABLE",
      }),
      503,
      "Service Unavailable"
    );

    await assert.rejects(
      async () => {
        await queryRepository("repo-1", { query: "test" });
      },
      (err: unknown) => {
        assert(err instanceof ApiClientError);
        assert.strictEqual(err.status, 503);
        assert.strictEqual(err.code, "SERVICE_UNAVAILABLE");
        assert.strictEqual(err.message, "The AI reasoning service is currently unavailable.");
        assert.strictEqual(err.detail, "The AI reasoning service is currently unavailable.");
        return true;
      }
    );
  });

  it("formats validation error arrays into clean messages", async () => {
    mockFetchError(
      JSON.stringify({
        detail: [
          { loc: ["body", "query"], msg: "Field required", type: "missing" },
          { loc: ["body", "limit"], msg: "Input should be less than or equal to 100", type: "value_error" },
        ],
      }),
      422,
      "Unprocessable Entity"
    );

    await assert.rejects(
      async () => {
        await queryRepository("repo-1", { query: "" });
      },
      (err: unknown) => {
        assert(err instanceof ApiClientError);
        assert.strictEqual(err.status, 422);
        assert(err.message.includes("query: Field required"));
        assert(err.message.includes("limit: Input should be less than or equal to 100"));
        assert(Array.isArray(err.detail));
        return true;
      }
    );
  });

  // 6. Non-JSON or empty error response
  it("handles empty error response safely", async () => {
    mockFetchError("", 500, "Internal Server Error", "text/plain");

    await assert.rejects(
      async () => {
        await getHealth();
      },
      (err: unknown) => {
        assert(err instanceof ApiClientError);
        assert.strictEqual(err.status, 500);
        assert.strictEqual(err.message, "Internal Server Error");
        return true;
      }
    );
  });

  it("handles non-JSON error response safely", async () => {
    mockFetchError("Bad Gateway: upstream failed", 502, "Bad Gateway", "text/plain");

    await assert.rejects(
      async () => {
        await getReadiness();
      },
      (err: unknown) => {
        assert(err instanceof ApiClientError);
        assert.strictEqual(err.status, 502);
        assert.strictEqual(err.message, "Bad Gateway: upstream failed");
        return true;
      }
    );
  });

  // 7. Network error propagation
  it("propagates network errors without swallowing them", async () => {
    globalThis.fetch = (async () => {
      throw new TypeError("Failed to fetch");
    }) as typeof fetch;

    await assert.rejects(
      async () => {
        await getHealth();
      },
      (err: unknown) => {
        assert(err instanceof TypeError);
        assert.strictEqual((err as TypeError).message, "Failed to fetch");
        return true;
      }
    );
  });

  // 8. Abort signal forwarding
  it("forwards AbortSignal and propagates abort errors", async () => {
    const controller = new AbortController();
    globalThis.fetch = (async (_input: unknown, init?: RequestInit) => {
      if (init?.signal?.aborted) {
        throw new DOMException("This operation was aborted", "AbortError");
      }
      return new Promise((_, reject) => {
        init?.signal?.addEventListener("abort", () => {
          reject(new DOMException("This operation was aborted", "AbortError"));
        });
      });
    }) as typeof fetch;

    const promise = queryRepository("repo-1", { query: "abort test" }, {
      signal: controller.signal,
    });

    controller.abort();

    await assert.rejects(
      async () => {
        await promise;
      },
      (err: unknown) => {
        assert.strictEqual((err as DOMException).name, "AbortError");
        return true;
      }
    );
  });

  // 9. Sensitive account mutation 401 retry exclusion
  it("excludes auth, password, reauthenticate, and non-GET identity mutations from 401 auto-retry", () => {
    assert.strictEqual(isNonRetryableAuthOrAccountPath("/api/v1/auth/login", "POST"), true);
    assert.strictEqual(
      isNonRetryableAuthOrAccountPath("/api/v1/account/password/set", "POST"),
      true
    );
    assert.strictEqual(
      isNonRetryableAuthOrAccountPath("/api/v1/account/password/change", "POST"),
      true
    );
    assert.strictEqual(
      isNonRetryableAuthOrAccountPath("/api/v1/account/reauthenticate", "POST"),
      true
    );
    assert.strictEqual(
      isNonRetryableAuthOrAccountPath("/api/v1/account/reauthenticate/exchange", "POST"),
      true
    );
    assert.strictEqual(
      isNonRetryableAuthOrAccountPath("/api/v1/account/identities/google", "DELETE"),
      true
    );
    assert.strictEqual(
      isNonRetryableAuthOrAccountPath("/api/v1/account/identities/github/link", "POST"),
      true
    );
    assert.strictEqual(
      isNonRetryableAuthOrAccountPath("/api/v1/account/identities", "GET"),
      false
    );
    assert.strictEqual(isNonRetryableAuthOrAccountPath("/api/v1/account/profile", "PATCH"), false);
    assert.strictEqual(isNonRetryableAuthOrAccountPath("/api/v1/repositories", "GET"), false);
  });
});
