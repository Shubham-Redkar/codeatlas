import type { RepositoryFileItem } from "@/lib/types";

export interface ExplorerSourceTarget {
  filePath: string;
  startLine?: number;
  endLine?: number;
}

export interface LineHighlightRange {
  startLine: number;
  endLine: number;
}

/**
 * Resolve an Explorer navigation target to an exact RepositoryFileItem by path.
 */
export function resolveTargetFile(
  files: RepositoryFileItem[],
  target: ExplorerSourceTarget | null | undefined,
): RepositoryFileItem | null {
  if (!target || !target.filePath) {
    return null;
  }
  return files.find((file) => file.path === target.filePath) ?? null;
}

export interface PersistedFileResolution {
  file: RepositoryFileItem | null;
  stalePersistedPath: boolean;
}

/**
 * Resolve persisted file path against the repository file list, falling back to files[0]
 * when the persisted path is missing or stale.
 */
export function resolvePersistedOrDefaultFile(
  files: RepositoryFileItem[],
  persistedFilePath: string | null | undefined,
): PersistedFileResolution {
  if (persistedFilePath) {
    const matched = resolveTargetFile(files, { filePath: persistedFilePath });
    if (matched) {
      return { file: matched, stalePersistedPath: false };
    }
    return { file: files[0] ?? null, stalePersistedPath: true };
  }
  return { file: files[0] ?? null, stalePersistedPath: false };
}

/**
 * Validate and clamp a 1-based line range against available source file content.
 * Returns null if content is unavailable/empty or startLine is invalid/out-of-range.
 */
export function normalizeHighlightRange(
  fileContent: string | null | undefined,
  startLine?: number,
  endLine?: number,
): LineHighlightRange | null {
  if (fileContent === null || fileContent === undefined || fileContent === "") {
    return null;
  }
  if (
    typeof startLine !== "number" ||
    !Number.isFinite(startLine) ||
    !Number.isInteger(startLine) ||
    startLine < 1
  ) {
    return null;
  }

  const totalLines = fileContent.split("\n").length;
  if (startLine > totalLines) {
    return null;
  }

  const rawEnd =
    typeof endLine === "number" && Number.isFinite(endLine) && Number.isInteger(endLine)
      ? endLine
      : startLine;

  const clampedEnd = Math.min(Math.max(rawEnd, startLine), totalLines);
  return {
    startLine,
    endLine: clampedEnd,
  };
}
