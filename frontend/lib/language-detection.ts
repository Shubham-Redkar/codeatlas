/**
 * Detect Monaco Editor programming language mode from file path and database language.
 */
export function detectMonacoLanguage(
  filePath: string,
  dbLanguage?: string | null
): string {
  if (dbLanguage) {
    const norm = dbLanguage.toLowerCase().trim();
    if (norm === "python") return "python";
    if (norm === "typescript") return "typescript";
    if (norm === "javascript") return "javascript";
    if (norm === "json") return "json";
    if (norm === "markdown") return "markdown";
  }

  const lower = filePath.toLowerCase().trim();
  const ext = lower.split(".").pop() || "";

  switch (ext) {
    case "py":
      return "python";
    case "js":
    case "mjs":
    case "cjs":
      return "javascript";
    case "ts":
      return "typescript";
    case "tsx":
      return "typescript";
    case "jsx":
      return "javascript";
    case "json":
      return "json";
    case "md":
    case "markdown":
      return "markdown";
    case "html":
    case "htm":
      return "html";
    case "css":
      return "css";
    case "scss":
    case "sass":
      return "scss";
    case "yaml":
    case "yml":
      return "yaml";
    case "sql":
      return "sql";
    case "sh":
    case "bash":
      return "shell";
    case "rs":
      return "rust";
    case "go":
      return "go";
    case "java":
      return "java";
    case "c":
    case "h":
      return "c";
    case "cpp":
    case "hpp":
    case "cc":
      return "cpp";
    case "xml":
      return "xml";
    case "ini":
    case "env":
    case "toml":
      return "ini";
    default:
      if (lower.endsWith("dockerfile")) return "dockerfile";
      if (lower.endsWith("makefile")) return "makefile";
      return "plaintext";
  }
}
