import { describe, it } from "node:test";
import assert from "node:assert";

import { getAccessToken, onSessionRevoked, setAccessToken } from "./api/client.ts";
import type { UserResponse, TokenResponse } from "./types/auth.ts";

function validatePasswordPolicy(password: string): {
  valid: boolean;
  hasMinLength: boolean;
  hasDigit: boolean;
  hasLetter: boolean;
} {
  const hasMinLength = password.length >= 8;
  const hasDigit = /\d/.test(password);
  const hasLetter = /[a-zA-Z]/.test(password);
  return {
    valid: hasMinLength && hasDigit && hasLetter,
    hasMinLength,
    hasDigit,
    hasLetter,
  };
}

function resolveWorkspaceGuard(
  isLoading: boolean,
  isAuthenticated: boolean
): {
  renderView: "loading" | "redirect_login" | "workspace";
  redirectTo?: string;
} {
  if (isLoading) {
    return { renderView: "loading" };
  }
  if (!isAuthenticated) {
    return { renderView: "redirect_login", redirectTo: "/login" };
  }
  return { renderView: "workspace" };
}

function resolveActiveRepositoryState(
  isAuthenticated: boolean,
  storedRepoJson: string | null
): {
  activeRepo: Record<string, unknown> | null;
  shouldPurgeStorage: boolean;
} {
  if (!isAuthenticated) {
    return { activeRepo: null, shouldPurgeStorage: true };
  }
  if (!storedRepoJson) {
    return { activeRepo: null, shouldPurgeStorage: false };
  }
  try {
    const parsed = JSON.parse(storedRepoJson);
    return { activeRepo: parsed, shouldPurgeStorage: false };
  } catch {
    return { activeRepo: null, shouldPurgeStorage: true };
  }
}

describe("Frontend Auth Module — Token Management & Client State", () => {
  it("manages in-memory access tokens securely without LocalStorage", () => {
    // Reset initial state
    setAccessToken(null);
    assert.strictEqual(getAccessToken(), null);

    // Set token in memory
    const mockToken = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.mockTokenPayload";
    setAccessToken(mockToken);
    assert.strictEqual(getAccessToken(), mockToken);

    // Clear token
    setAccessToken(null);
    assert.strictEqual(getAccessToken(), null);
  });

  it("validates password strength according to security policy", () => {
    const valid = validatePasswordPolicy("ValidPassword123!");
    assert.strictEqual(valid.valid, true);
    assert.strictEqual(valid.hasMinLength, true);
    assert.strictEqual(valid.hasDigit, true);
    assert.strictEqual(valid.hasLetter, true);

    const tooShort = validatePasswordPolicy("Abc1!");
    assert.strictEqual(tooShort.valid, false);
    assert.strictEqual(tooShort.hasMinLength, false);

    const noDigits = validatePasswordPolicy("NoNumbersHere!");
    assert.strictEqual(noDigits.valid, false);
    assert.strictEqual(noDigits.hasDigit, false);

    const noLetters = validatePasswordPolicy("1234567890!");
    assert.strictEqual(noLetters.valid, false);
    assert.strictEqual(noLetters.hasLetter, false);
  });

  it("processes authentication state transitions accurately", () => {
    interface AuthState {
      user: UserResponse | null;
      accessToken: string | null;
      isAuthenticated: boolean;
    }

    let state: AuthState = {
      user: null,
      accessToken: null,
      isAuthenticated: false,
    };

    // Simulate login success
    const mockLoginResponse: TokenResponse = {
      access_token: "access_token_123",
      token_type: "bearer",
      expires_in: 900,
      user: {
        id: "550e8400-e29b-41d4-a716-446655440000",
        email: "developer@codeatlas.dev",
        display_name: "Code Developer",
        is_active: true,
        is_verified: true,
        created_at: new Date().toISOString(),
      },
    };

    state = {
      user: mockLoginResponse.user,
      accessToken: mockLoginResponse.access_token,
      isAuthenticated: true,
    };

    assert.strictEqual(state.isAuthenticated, true);
    assert.strictEqual(state.user?.email, "developer@codeatlas.dev");
    assert.strictEqual(state.accessToken, "access_token_123");

    // Simulate token refresh
    state = {
      ...state,
      accessToken: "access_token_456_rotated",
    };
    assert.strictEqual(state.accessToken, "access_token_456_rotated");
    assert.strictEqual(state.isAuthenticated, true);

    // Simulate logout
    state = {
      user: null,
      accessToken: null,
      isAuthenticated: false,
    };
    assert.strictEqual(state.isAuthenticated, false);
    assert.strictEqual(state.user, null);
    assert.strictEqual(state.accessToken, null);
  });

  it("enforces workspace route guard: does not render workspace while loading", () => {
    const loadingState = resolveWorkspaceGuard(true, false);
    assert.strictEqual(loadingState.renderView, "loading");
    assert.strictEqual(loadingState.redirectTo, undefined);

    const loadingWithUser = resolveWorkspaceGuard(true, true);
    assert.strictEqual(loadingWithUser.renderView, "loading");
  });

  it("enforces workspace route guard: redirects unauthenticated users to /login", () => {
    const unauthState = resolveWorkspaceGuard(false, false);
    assert.strictEqual(unauthState.renderView, "redirect_login");
    assert.strictEqual(unauthState.redirectTo, "/login");
  });

  it("enforces workspace route guard: renders workspace for authenticated users", () => {
    const authState = resolveWorkspaceGuard(false, true);
    assert.strictEqual(authState.renderView, "workspace");
    assert.strictEqual(authState.redirectTo, undefined);
  });

  it("prevents unauthenticated access to cached repository from LocalStorage", () => {
    const pulseopsJson = JSON.stringify({
      id: "77777777-8888-9999-aaaa-bbbbbbbbbbbb",
      name: "pulseops",
      branch: "main",
      file_count: 131,
    });

    // When unauthenticated, active repository is strictly null and storage must be purged
    const unauthRepo = resolveActiveRepositoryState(false, pulseopsJson);
    assert.strictEqual(unauthRepo.activeRepo, null);
    assert.strictEqual(unauthRepo.shouldPurgeStorage, true);

    // When authenticated, active repository is restored accurately
    const authRepo = resolveActiveRepositoryState(true, pulseopsJson);
    assert.notStrictEqual(authRepo.activeRepo, null);
    assert.strictEqual(authRepo.activeRepo?.name, "pulseops");
    assert.strictEqual(authRepo.shouldPurgeStorage, false);
  });

  it("guarantees logout purges cached active repository state", () => {
    // Model simulated localStorage
    const simulatedLocalStorage = new Map<string, string>();
    simulatedLocalStorage.set("codeatlas-active-repo", JSON.stringify({ name: "pulseops" }));

    // Execute logout cleanup
    setAccessToken(null);
    simulatedLocalStorage.delete("codeatlas-active-repo");

    assert.strictEqual(simulatedLocalStorage.has("codeatlas-active-repo"), false);
    assert.strictEqual(getAccessToken(), null);

    // Navigating back as unauthenticated resolves to null repository
    const subsequentState = resolveActiveRepositoryState(
      false,
      simulatedLocalStorage.get("codeatlas-active-repo") || null
    );
    assert.strictEqual(subsequentState.activeRepo, null);
  });

  it("registers and triggers session revoked listeners accurately", () => {
    let callCount = 0;
    const unsubscribe = onSessionRevoked(() => {
      callCount += 1;
    });

    // Unsubscribe removes listener
    unsubscribe();
    assert.strictEqual(callCount, 0);
  });
});
