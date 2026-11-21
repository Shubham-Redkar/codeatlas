import { afterEach, beforeEach, describe, it } from "node:test";
import assert from "node:assert";

import {
  ApiClientError,
  getAccessToken,
  getRepositoryFiles,
  getRootServiceInfo,
  onSessionRevoked,
  setAccessToken,
} from "./api/client.ts";

describe("Refresh Concurrency & 401 Auto-Retry Regression", () => {
  const originalFetch = globalThis.fetch;

  beforeEach(() => {
    setAccessToken("initial_expired_token");
  });

  afterEach(() => {
    globalThis.fetch = originalFetch;
    setAccessToken(null);
  });

  it("sends only ONE refresh request when multiple concurrent calls receive 401, reuses token, and retries successfully", async () => {
    let refreshCallCount = 0;
    let repoCallCount = 0;
    let infoCallCount = 0;

    const seenAuthHeaders: string[] = [];

    globalThis.fetch = (async (input: string | URL | Request, init?: RequestInit) => {
      const url = String(input);
      const authHeader = (init?.headers as Headers)?.get?.("Authorization") ||
        (init?.headers as Record<string, string>)?.[("Authorization")] ||
        "";

      // Track all non-refresh calls
      if (url.includes("/repositories/repo-1/files")) {
        repoCallCount++;
        seenAuthHeaders.push(authHeader);
        if (authHeader === "Bearer initial_expired_token") {
          return new Response(JSON.stringify({ detail: "Token expired" }), {
            status: 401,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response(JSON.stringify([{ id: "f1", path: "src/index.ts" }]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }

      if (url.includes("/api/backend/") && !url.includes("/auth/")) {
        infoCallCount++;
        seenAuthHeaders.push(authHeader);
        if (authHeader === "Bearer initial_expired_token") {
          return new Response(JSON.stringify({ detail: "Token expired" }), {
            status: 401,
            headers: { "Content-Type": "application/json" },
          });
        }
        return new Response(JSON.stringify({ service: "CodeAtlas" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }

      // Refresh endpoint with artificial delay to ensure concurrency window
      if (url.includes("/api/v1/auth/refresh")) {
        refreshCallCount++;
        await new Promise((resolve) => setTimeout(resolve, 20));
        return new Response(
          JSON.stringify({
            access_token: "fresh_rotated_access_token_999",
            token_type: "bearer",
            expires_in: 900,
            user: {
              id: "550e8400-e29b-41d4-a716-446655440000",
              email: "test@codeatlas.dev",
              display_name: "Test User",
              is_active: true,
              is_verified: true,
              created_at: new Date().toISOString(),
            },
          }),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          }
        );
      }

      return new Response("Not found", { status: 404 });
    }) as typeof fetch;

    // Trigger 3 simultaneous API requests that all receive 401 simultaneously
    const [result1, result2, result3] = await Promise.all([
      getRepositoryFiles("repo-1"),
      getRootServiceInfo(),
      getRepositoryFiles("repo-1"),
    ]);

    // 1. Verify only ONE refresh request was dispatched across all concurrent 401s
    assert.strictEqual(
      refreshCallCount,
      1,
      "Expected exactly 1 refresh request to be dispatched across all concurrent requests"
    );

    // 2. Verify all requests succeeded upon retry
    assert.deepStrictEqual(result1, [{ id: "f1", path: "src/index.ts" }]);
    assert.deepStrictEqual(result2, { service: "CodeAtlas" });
    assert.deepStrictEqual(result3, [{ id: "f1", path: "src/index.ts" }]);

    // 3. Verify in-memory access token was updated to the fresh rotated token
    assert.strictEqual(getAccessToken(), "fresh_rotated_access_token_999");

    // 4. Verify retry requests used the fresh token
    const retriedHeaders = seenAuthHeaders.filter(
      (h) => h === "Bearer fresh_rotated_access_token_999"
    );
    assert.strictEqual(
      retriedHeaders.length,
      3,
      "Expected all 3 requests to retry with the fresh rotated token"
    );
    assert.strictEqual(repoCallCount, 4, "Expected 2 initial calls + 2 retried calls to repo files endpoint");
    assert.strictEqual(infoCallCount, 2, "Expected 1 initial call + 1 retried call to info endpoint");
  });

  it("retries at most once and does not infinitely loop if retried request also returns 401", async () => {
    let callCount = 0;
    let refreshCount = 0;

    globalThis.fetch = (async (input: string | URL | Request) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/refresh")) {
        refreshCount++;
        return new Response(
          JSON.stringify({
            access_token: "new_token_attempt",
            token_type: "bearer",
            expires_in: 900,
            user: { id: "1", email: "a@b.com", display_name: "A", is_active: true, is_verified: true, created_at: "" },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }

      // Endpoint persistently returns 401 even with new token
      callCount++;
      return new Response(JSON.stringify({ detail: "Permission denied" }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      });
    }) as typeof fetch;

    await assert.rejects(
      async () => {
        await getRepositoryFiles("repo-persistent-401");
      },
      (err: unknown) => {
        assert(err instanceof ApiClientError);
        assert.strictEqual((err as ApiClientError).status, 401);
        return true;
      }
    );

    // Exactly 1 initial attempt + 1 retry attempt = 2 calls
    assert.strictEqual(callCount, 2, "Expected exactly 1 initial call + 1 retry call (at most once)");
    assert.strictEqual(refreshCount, 1, "Expected exactly 1 refresh call");
  });

  it("transitions client to unauthenticated state and fires revoked listener when refresh fails", async () => {
    let sessionRevokedFired = false;
    const unsubscribe = onSessionRevoked(() => {
      sessionRevokedFired = true;
    });

    globalThis.fetch = (async (input: string | URL | Request) => {
      const url = String(input);
      if (url.includes("/api/v1/auth/refresh")) {
        return new Response(
          JSON.stringify({ detail: "Refresh token revoked or expired" }),
          { status: 401, headers: { "Content-Type": "application/json" } }
        );
      }

      return new Response(JSON.stringify({ detail: "Unauthorized" }), {
        status: 401,
        headers: { "Content-Type": "application/json" },
      });
    }) as typeof fetch;

    await assert.rejects(
      async () => {
        await getRepositoryFiles("repo-revoked");
      },
      (err: unknown) => {
        assert(err instanceof ApiClientError);
        assert.strictEqual((err as ApiClientError).status, 401);
        return true;
      }
    );

    // In-memory token cleared and session revoked listener notified
    assert.strictEqual(getAccessToken(), null, "Access token must be cleared to null upon refresh failure");
    assert.strictEqual(sessionRevokedFired, true, "onSessionRevoked callback must be invoked");
    unsubscribe();
  });
});
