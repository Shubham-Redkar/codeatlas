import { describe, it, afterEach } from "node:test";
import assert from "node:assert";

import {
  adoptTokenResponse,
  changeAccountPassword,
  exchangeOAuthReauthHandoff,
  getAccountIdentities,
  reauthenticateWithPassword,
  setInitialPassword,
  startIdentityLinking,
  startOAuthReauthentication,
  unlinkIdentity,
  updateAccountProfile,
} from "./account.ts";
import {
  bumpAuthMutationEpoch,
  getAccessToken,
  isNonRetryableAuthOrAccountPath,
  refreshAuthSession,
  setAccessToken,
} from "./client.ts";
import type { TokenResponse } from "../types/auth.ts";

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
  setAccessToken(null);
});

describe("account API client", () => {
  it("marks sensitive account and auth paths as non-retryable on 401", () => {
    assert.strictEqual(
      isNonRetryableAuthOrAccountPath("/api/v1/account/password/set", "POST"),
      true,
    );
    assert.strictEqual(
      isNonRetryableAuthOrAccountPath("/api/v1/account/password/change", "POST"),
      true,
    );
    assert.strictEqual(
      isNonRetryableAuthOrAccountPath("/api/v1/account/reauthenticate", "POST"),
      true,
    );
    assert.strictEqual(
      isNonRetryableAuthOrAccountPath("/api/v1/account/identities/google", "DELETE"),
      true,
    );
    assert.strictEqual(
      isNonRetryableAuthOrAccountPath(
        "/api/v1/account/identities/github/link",
        "POST",
      ),
      true,
    );
    assert.strictEqual(
      isNonRetryableAuthOrAccountPath(
        "/api/v1/account/reauthenticate/oauth/google/start",
        "POST",
      ),
      true,
    );
    assert.strictEqual(
      isNonRetryableAuthOrAccountPath(
        "/api/v1/account/reauthenticate/exchange",
        "POST",
      ),
      true,
    );
    assert.strictEqual(
      isNonRetryableAuthOrAccountPath("/api/v1/repositories", "GET"),
      false,
    );
  });

  it("adopts TokenResponse into in-memory access token state", () => {
    const tokenRes: TokenResponse = {
      access_token: "fresh-access-token",
      token_type: "bearer",
      expires_in: 900,
      user: {
        id: "user-1",
        email: "dev@example.com",
        display_name: "Dev",
        is_active: true,
        is_verified: true,
        created_at: "2026-01-01T00:00:00Z",
      },
    };

    adoptTokenResponse(tokenRes);
    assert.strictEqual(getAccessToken(), "fresh-access-token");
  });

  it("prevents stale refreshAuthSession from overwriting a newer mutation epoch", async () => {
    setAccessToken("initial-token");

    globalThis.fetch = (async () => {
      // Simulate a newer password mutation adopting a fresh token while refresh is in flight.
      bumpAuthMutationEpoch();
      setAccessToken("newer-mutated-token");

      return new Response(
        JSON.stringify({
          access_token: "stale-refresh-token",
          token_type: "bearer",
          expires_in: 900,
          user: {
            id: "user-1",
            email: "dev@example.com",
            display_name: "Dev",
            is_active: true,
            is_verified: true,
            created_at: "2026-01-01T00:00:00Z",
          },
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      );
    }) as typeof fetch;

    const refreshed = await refreshAuthSession();
    assert.strictEqual(refreshed.access_token, "stale-refresh-token");
    assert.strictEqual(getAccessToken(), "newer-mutated-token");
  });

  it("sends X-Reauth-Token header for setInitialPassword, startIdentityLinking, and unlinkIdentity", async () => {
    const calls: Array<{ url: string; method: string; reauthHeader: string | null }> =
      [];
    setAccessToken("session-token");

    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const headers = new Headers(init?.headers);
      calls.push({
        url: String(input),
        method: init?.method ?? "GET",
        reauthHeader: headers.get("X-Reauth-Token"),
      });

      if (String(input).includes("/link/start")) {
        return new Response(
          JSON.stringify({
            provider: "google",
            authorization_url: "https://accounts.google.com/o/oauth2/v2/auth",
            expires_in: 600,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }

      return new Response(
        JSON.stringify({
          access_token: "rotated-token",
          token_type: "bearer",
          expires_in: 900,
          user: {
            id: "user-1",
            email: "dev@example.com",
            display_name: "Dev",
            is_active: true,
            is_verified: true,
            created_at: "2026-01-01T00:00:00Z",
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as typeof fetch;

    await setInitialPassword({ new_password: "NewPassword123!" }, "proof-1");
    await startIdentityLinking("google", "proof-2");
    await unlinkIdentity("github", "proof-3");

    assert.strictEqual(calls.length, 3);
    assert.strictEqual(calls[0].reauthHeader, "proof-1");
    assert.strictEqual(calls[1].reauthHeader, "proof-2");
    assert.strictEqual(calls[2].reauthHeader, "proof-3");
    assert.strictEqual(calls[2].method, "DELETE");
  });

  it("calls profile, identities, password change, and reauthentication endpoints", async () => {
    const paths: string[] = [];
    setAccessToken("session-token");

    globalThis.fetch = (async (input: RequestInfo | URL) => {
      const url = String(input);
      paths.push(url);
      if (url.endsWith("/api/v1/account/profile")) {
        return new Response(
          JSON.stringify({
            id: "user-1",
            email: "dev@example.com",
            display_name: "Updated Name",
            is_active: true,
            is_verified: true,
            created_at: "2026-01-01T00:00:00Z",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.endsWith("/api/v1/account/identities")) {
        return new Response(
          JSON.stringify({
            has_password: true,
            usable_auth_methods_count: 1,
            identities: [],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/reauthenticate/google/start")) {
        return new Response(
          JSON.stringify({
            provider: "google",
            authorization_url: "https://accounts.google.com/o/oauth2/v2/auth",
            expires_in: 600,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (
        url.endsWith("/reauthenticate") ||
        url.endsWith("/reauthenticate/handoff")
      ) {
        return new Response(
          JSON.stringify({
            reauth_token: "proof-abc",
            expires_in: 300,
            expires_at: "2026-12-14T22:00:00Z",
            purpose: "link_identity",
            target: "google",
            auth_method: "password",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({
          access_token: "rotated",
          token_type: "bearer",
          expires_in: 900,
          user: {
            id: "user-1",
            email: "dev@example.com",
            display_name: "Updated Name",
            is_active: true,
            is_verified: true,
            created_at: "2026-01-01T00:00:00Z",
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as typeof fetch;

    await updateAccountProfile({ display_name: "Updated Name" });
    await getAccountIdentities();
    await reauthenticateWithPassword({
      password: "Password123!",
      purpose: "link_identity",
      target: "google",
    });
    await startOAuthReauthentication("google", {
      purpose: "set_password",
      target: null,
    });
    await exchangeOAuthReauthHandoff();
    await changeAccountPassword({
      current_password: "Password123!",
      new_password: "NewPassword123!",
    });

    assert.strictEqual(paths.length, 6);
  });
});
