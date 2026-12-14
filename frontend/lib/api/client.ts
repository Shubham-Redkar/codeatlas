import type {
  ApiErrorPayload,
  ApiValidationErrorItem,
  CodeQueryRequest,
  CodeQueryResponse,
  FileDependencyResponse,
  HealthResponse,
  ReadinessResponse,
  RepositoryCreateRequest,
  RepositoryFileContentResponse,
  RepositoryFileItem,
  RepositoryResponse,
  RootServiceResponse,
  TokenResponse,
  UserLoginRequest,
  UserRegisterRequest,
  UserResponse,
} from "../types";

export const DEFAULT_BASE_PATH = "/api/backend";

let inMemoryAccessToken: string | null = null;
let authMutationEpoch = 0;

export function getAccessToken(): string | null {
  return inMemoryAccessToken;
}

export function setAccessToken(token: string | null): void {
  inMemoryAccessToken = token;
}

export function getAuthMutationEpoch(): number {
  return authMutationEpoch;
}

export function bumpAuthMutationEpoch(): number {
  authMutationEpoch += 1;
  return authMutationEpoch;
}

/**
 * Custom error class representing an HTTP or API error from the backend.
 */
export class ApiClientError extends Error {
  public readonly status: number;
  public readonly code?: string;
  public readonly detail?: unknown;
  public readonly retryAfterSeconds?: number;

  constructor(
    status: number,
    message: string,
    options?: {
      code?: string;
      detail?: unknown;
      retryAfterSeconds?: number;
      cause?: unknown;
    }
  ) {
    super(message, options?.cause ? { cause: options.cause } : undefined);
    this.name = "ApiClientError";
    this.status = status;
    this.code = options?.code;
    this.detail = options?.detail;
    this.retryAfterSeconds = options?.retryAfterSeconds;
    Object.setPrototypeOf(this, new.target.prototype);
  }
}

/**
 * Optional request configuration for API client operations.
 */
export interface RequestOptions {
  signal?: AbortSignal;
  headers?: HeadersInit;
  basePath?: string;
  _retry?: boolean;
}

type SessionRevokedListener = () => void;
const sessionRevokedListeners = new Set<SessionRevokedListener>();

export function onSessionRevoked(listener: SessionRevokedListener): () => void {
  sessionRevokedListeners.add(listener);
  return () => {
    sessionRevokedListeners.delete(listener);
  };
}

function notifySessionRevoked(): void {
  for (const listener of sessionRevokedListeners) {
    try {
      listener();
    } catch {
      // Ignore listener errors
    }
  }
}

/**
 * Build a full URL string from the base path and relative endpoint.
 */
function buildUrl(basePath: string, path: string): string {
  const normalizedBase = basePath.replace(/\/+$/, "");
  if (!path || path === "/") {
    return `${normalizedBase}/`;
  }
  const normalizedPath = path.replace(/^\/+/, "");
  return `${normalizedBase}/${normalizedPath}`;
}

/**
 * Format validation errors returned by FastAPI into a human-readable message.
 */
function formatValidationErrors(items: ApiValidationErrorItem[]): string {
  const messages = items.map((item) => {
    const loc = item.loc.filter((part) => part !== "body").join(".");
    return loc ? `${loc}: ${item.msg}` : item.msg;
  });
  return `Validation error: ${messages.join("; ")}`;
}

/**
 * Centralized fetch helper for executing requests and parsing typed JSON responses.
 */
export function isNonRetryableAuthOrAccountPath(
  path: string,
  method = "GET"
): boolean {
  const upperMethod = method.toUpperCase();
  if (
    path.includes("/api/v1/auth/") ||
    path.includes("/api/v1/account/password/") ||
    path.includes("/api/v1/account/reauthenticate")
  ) {
    return true;
  }
  if (path.includes("/api/v1/account/identities") && upperMethod !== "GET") {
    return true;
  }
  return false;
}

export async function requestJson<T>(
  method: string,
  path: string,
  body?: unknown,
  options?: RequestOptions
): Promise<T> {
  const basePath = options?.basePath ?? DEFAULT_BASE_PATH;
  const url = buildUrl(basePath, path);

  const headers = new Headers(options?.headers);
  if (inMemoryAccessToken && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${inMemoryAccessToken}`);
  }
  if (body !== undefined) {
    if (!headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
  }

  const response = await fetch(url, {
    method,
    headers,
    credentials: "include",
    body: body !== undefined ? JSON.stringify(body) : undefined,
    signal: options?.signal,
  });

  if (!response.ok) {
    // Attempt automatic refresh on 401 for non-auth endpoints, but never retry
    // non-idempotent sensitive account mutations or reauthentication requests.
    if (
      response.status === 401 &&
      !options?._retry &&
      !isNonRetryableAuthOrAccountPath(path, method)
    ) {
      try {
        const refreshed = await refreshAuthSession(options);
        const retryHeaders = new Headers(options?.headers);
        retryHeaders.set("Authorization", `Bearer ${refreshed.access_token}`);
        return await requestJson<T>(method, path, body, {
          ...options,
          headers: retryHeaders,
          _retry: true,
        });
      } catch {
        setAccessToken(null);
        notifySessionRevoked();
      }
    }

    const rawText = await response.text();
    let errorDetail: unknown = undefined;
    let errorCode: string | undefined = undefined;
    let errorMessage = response.statusText || `Request failed with status ${response.status}`;

    if (rawText) {
      try {
        const parsed = JSON.parse(rawText) as ApiErrorPayload;
        errorDetail = parsed.detail;
        errorCode = parsed.code;

        if (typeof parsed.detail === "string" && parsed.detail.trim().length > 0) {
          errorMessage = parsed.detail;
        } else if (Array.isArray(parsed.detail) && parsed.detail.length > 0) {
          errorMessage = formatValidationErrors(parsed.detail as ApiValidationErrorItem[]);
        }
      } catch {
        // Non-JSON response (e.g. HTML proxy error or plain text)
        if (rawText.trim().length > 0 && rawText.length < 200) {
          errorMessage = rawText.trim();
        }
      }
    }

    const retryAfterHeader = response.headers.get("Retry-After");
    const retryAfterParsed = retryAfterHeader ? Number.parseInt(retryAfterHeader, 10) : NaN;
    const retryAfterSeconds = Number.isFinite(retryAfterParsed) && retryAfterParsed > 0
      ? retryAfterParsed
      : undefined;

    throw new ApiClientError(response.status, errorMessage, {
      code: errorCode,
      detail: errorDetail,
      retryAfterSeconds,
    });
  }

  // Handle successful response
  const rawText = await response.text();
  if (!rawText || rawText.trim().length === 0) {
    return {} as T;
  }

  return JSON.parse(rawText) as T;
}

// ============================================================================
// System & Health Endpoints
// ============================================================================

/**
 * Fetch basic API information from root endpoint.
 * GET /
 */
export async function getRootServiceInfo(
  options?: RequestOptions
): Promise<RootServiceResponse> {
  return requestJson<RootServiceResponse>("GET", "/", undefined, options);
}

/**
 * Check application liveness.
 * GET /health
 */
export async function getHealth(
  options?: RequestOptions
): Promise<HealthResponse> {
  return requestJson<HealthResponse>("GET", "/health", undefined, options);
}

/**
 * Check application readiness and database connectivity.
 * GET /health/ready
 */
export async function getReadiness(
  options?: RequestOptions
): Promise<ReadinessResponse> {
  return requestJson<ReadinessResponse>("GET", "/health/ready", undefined, options);
}

// ============================================================================
// Repository Ingestion Endpoints
// ============================================================================

/**
 * Ingest and index a Git repository.
 * POST /api/v1/repositories
 */
export async function createRepository(
  request: RepositoryCreateRequest,
  options?: RequestOptions
): Promise<RepositoryResponse> {
  return requestJson<RepositoryResponse>(
    "POST",
    "/api/v1/repositories",
    request,
    options
  );
}

/**
 * List all indexed files for a repository.
 * GET /api/v1/repositories/{repository_id}/files
 */
export async function getRepositoryFiles(
  repositoryId: string,
  options?: RequestOptions
): Promise<RepositoryFileItem[]> {
  return requestJson<RepositoryFileItem[]>(
    "GET",
    `/api/v1/repositories/${encodeURIComponent(repositoryId)}/files`,
    undefined,
    options
  );
}

/**
 * Retrieve verified raw source code content for a repository file.
 * GET /api/v1/repositories/files/{file_id}/content
 */
export async function getRepositoryFileContent(
  fileId: string,
  repositoryId?: string,
  options?: RequestOptions
): Promise<RepositoryFileContentResponse> {
  const path = repositoryId
    ? `/api/v1/repositories/${encodeURIComponent(repositoryId)}/files/${encodeURIComponent(fileId)}/content`
    : `/api/v1/repositories/files/${encodeURIComponent(fileId)}/content`;

  return requestJson<RepositoryFileContentResponse>(
    "GET",
    path,
    undefined,
    options
  );
}

// ============================================================================
// Dependency Graph Endpoints
// ============================================================================

/**
 * Get direct and transitive dependencies and dependents for a file.
 * GET /api/v1/repositories/files/{file_id}/dependencies
 */
export async function getFileDependencies(
  fileId: string,
  options?: RequestOptions
): Promise<FileDependencyResponse> {
  return requestJson<FileDependencyResponse>(
    "GET",
    `/api/v1/repositories/files/${encodeURIComponent(fileId)}/dependencies`,
    undefined,
    options
  );
}

// ============================================================================
// Reasoning & Query Endpoints
// ============================================================================

/**
 * Ask a natural language question about a repository using hybrid retrieval and reasoning.
 * POST /api/v1/repositories/{repository_id}/query
 */
export async function queryRepository(
  repositoryId: string,
  request: CodeQueryRequest,
  options?: RequestOptions
): Promise<CodeQueryResponse> {
  return requestJson<CodeQueryResponse>(
    "POST",
    `/api/v1/repositories/${encodeURIComponent(repositoryId)}/query`,
    request,
    options
  );
}

// ============================================================================
// Repository Listing Endpoints
// ============================================================================

/**
 * List all repositories accessible to the user (user-owned + legacy unassigned).
 * GET /api/v1/repositories
 */
export async function listRepositories(
  options?: RequestOptions
): Promise<RepositoryResponse[]> {
  return requestJson<RepositoryResponse[]>(
    "GET",
    "/api/v1/repositories",
    undefined,
    options
  );
}

// ============================================================================
// Authentication Endpoints
// ============================================================================

/**
 * Register a new user account with email and password.
 * POST /api/v1/auth/register
 */
export async function registerUser(
  request: UserRegisterRequest,
  options?: RequestOptions
): Promise<TokenResponse> {
  const res = await requestJson<TokenResponse>(
    "POST",
    "/api/v1/auth/register",
    request,
    options
  );
  bumpAuthMutationEpoch();
  if (res.access_token) {
    setAccessToken(res.access_token);
  }
  return res;
}

/**
 * Log into an existing account with email and password.
 * POST /api/v1/auth/login
 */
export async function loginUser(
  request: UserLoginRequest,
  options?: RequestOptions
): Promise<TokenResponse> {
  const res = await requestJson<TokenResponse>(
    "POST",
    "/api/v1/auth/login",
    request,
    options
  );
  bumpAuthMutationEpoch();
  if (res.access_token) {
    setAccessToken(res.access_token);
  }
  return res;
}

let activeRefreshPromise: Promise<TokenResponse> | null = null;

/**
 * Rotate refresh session and obtain a fresh access token.
 * POST /api/v1/auth/refresh
 * Concurrent callers share a single in-flight refresh request to prevent token family reuse errors.
 */
export async function refreshAuthSession(
  options?: RequestOptions
): Promise<TokenResponse> {
  if (activeRefreshPromise) {
    return activeRefreshPromise;
  }

  const startEpoch = authMutationEpoch;
  activeRefreshPromise = (async () => {
    try {
      const res = await requestJson<TokenResponse>(
        "POST",
        "/api/v1/auth/refresh",
        {},
        { ...options, _retry: true }
      );
      if (res.access_token && authMutationEpoch === startEpoch) {
        setAccessToken(res.access_token);
      }
      return res;
    } finally {
      activeRefreshPromise = null;
    }
  })();

  return activeRefreshPromise;
}

/**
 * Log out and revoke the current refresh token session.
 * POST /api/v1/auth/logout
 */
export async function logoutUser(
  options?: RequestOptions
): Promise<{ message: string }> {
  bumpAuthMutationEpoch();
  try {
    return await requestJson<{ message: string }>(
      "POST",
      "/api/v1/auth/logout",
      {},
      options
    );
  } finally {
    bumpAuthMutationEpoch();
    setAccessToken(null);
  }
}

/**
 * Retrieve the current authenticated user profile.
 * GET /api/v1/auth/me
 */
export async function getCurrentUser(
  options?: RequestOptions
): Promise<UserResponse> {
  return requestJson<UserResponse>(
    "GET",
    "/api/v1/auth/me",
    undefined,
    options
  );
}
