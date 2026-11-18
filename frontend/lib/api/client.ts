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
} from "../types";

export const DEFAULT_BASE_PATH = "/api/backend";

/**
 * Custom error class representing an HTTP or API error from the backend.
 */
export class ApiClientError extends Error {
  public readonly status: number;
  public readonly code?: string;
  public readonly detail?: unknown;

  constructor(
    status: number,
    message: string,
    options?: {
      code?: string;
      detail?: unknown;
      cause?: unknown;
    }
  ) {
    super(message, options?.cause ? { cause: options.cause } : undefined);
    this.name = "ApiClientError";
    this.status = status;
    this.code = options?.code;
    this.detail = options?.detail;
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
async function requestJson<T>(
  method: string,
  path: string,
  body?: unknown,
  options?: RequestOptions
): Promise<T> {
  const basePath = options?.basePath ?? DEFAULT_BASE_PATH;
  const url = buildUrl(basePath, path);

  const headers = new Headers(options?.headers);
  if (body !== undefined) {
    if (!headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
  }

  const response = await fetch(url, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
    signal: options?.signal,
  });

  if (!response.ok) {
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

    throw new ApiClientError(response.status, errorMessage, {
      code: errorCode,
      detail: errorDetail,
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
