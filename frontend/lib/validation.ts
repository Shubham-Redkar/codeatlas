/**
 * Client-side validation helpers for repository ingestion.
 */

export interface ValidationResult {
  isValid: boolean;
  error?: string;
}

const GITHUB_SEGMENT_RE = /^[A-Za-z0-9._-]+$/;

/**
 * Validate a canonical public GitHub repository URL.
 * Requires https://github.com/<owner>/<repo> with no credentials, custom ports, or query/fragments.
 */
export function validateRepositoryUrl(url: string): ValidationResult {
  const trimmed = url.trim();
  if (!trimmed) {
    return {
      isValid: false,
      error: "Repository URL is required.",
    };
  }

  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return {
      isValid: false,
      error: "Please enter a valid URL (e.g. https://github.com/pallets/itsdangerous).",
    };
  }

  if (parsed.protocol !== "https:") {
    return {
      isValid: false,
      error: "Repository URL must use HTTPS (https://github.com/<owner>/<repo>).",
    };
  }

  if (parsed.username || parsed.password) {
    return {
      isValid: false,
      error: "Repository URL must not contain embedded credentials.",
    };
  }

  if (parsed.hostname.toLowerCase() !== "github.com") {
    return {
      isValid: false,
      error: "Only public GitHub repository URLs (https://github.com/<owner>/<repo>) are supported.",
    };
  }

  if (parsed.port) {
    return {
      isValid: false,
      error: "Repository URL must not specify a custom port.",
    };
  }

  if (parsed.search || parsed.hash) {
    return {
      isValid: false,
      error: "Repository URL must not include query parameters or fragments.",
    };
  }

  const segments = parsed.pathname.split("/").filter(Boolean);
  if (segments.length !== 2) {
    return {
      isValid: false,
      error: "Repository URL must follow https://github.com/<owner>/<repo>.",
    };
  }

  const [owner, repo] = segments;
  if (
    owner === "." ||
    owner === ".." ||
    repo === "." ||
    repo === ".." ||
    repo === ".git" ||
    !GITHUB_SEGMENT_RE.test(owner) ||
    !GITHUB_SEGMENT_RE.test(repo)
  ) {
    return {
      isValid: false,
      error: "Repository URL contains an invalid GitHub owner or repository name.",
    };
  }

  return { isValid: true };
}

/**
 * Validate an optional Git branch name.
 */
export function validateBranchName(branch?: string): ValidationResult {
  if (!branch) {
    return { isValid: true };
  }

  const trimmed = branch.trim();
  if (trimmed.length > 255) {
    return {
      isValid: false,
      error: "Branch name must not exceed 255 characters.",
    };
  }

  return { isValid: true };
}
