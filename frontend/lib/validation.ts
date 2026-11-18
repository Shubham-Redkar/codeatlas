/**
 * Client-side validation helpers for repository ingestion.
 */

export interface ValidationResult {
  isValid: boolean;
  error?: string;
}

/**
 * Validate a Git repository URL.
 * Requires non-empty string with http:// or https:// scheme and a valid hostname.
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
      error: "Please enter a valid URL (e.g. https://github.com/owner/repo).",
    };
  }

  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    return {
      isValid: false,
      error: "Repository URL must use HTTP or HTTPS protocol.",
    };
  }

  if (!parsed.hostname || !parsed.hostname.includes(".")) {
    return {
      isValid: false,
      error: "Repository URL must include a valid host domain.",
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
