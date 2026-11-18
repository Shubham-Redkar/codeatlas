export type Theme = "dark" | "light";

export const THEME_STORAGE_KEY = "codeatlas-theme";

/**
 * Resolves the effective theme based on stored user preference, system media query,
 * or default fallback ("dark").
 */
export function resolveTheme(
  storedTheme?: string | null,
  prefersDark?: boolean
): Theme {
  if (storedTheme === "dark" || storedTheme === "light") {
    return storedTheme;
  }
  if (typeof prefersDark === "boolean") {
    return prefersDark ? "dark" : "light";
  }
  return "dark";
}

/**
 * Applies the given theme class names to the target document element.
 * Safely handles server-side environments where document may be undefined.
 */
export function applyThemeToDocument(
  theme: Theme,
  targetDocument?: Document | null
): void {
  const doc =
    targetDocument ??
    (typeof document !== "undefined" ? document : null);

  if (!doc?.documentElement) {
    return;
  }

  const root = doc.documentElement;
  if (theme === "dark") {
    root.classList.add("dark");
    root.classList.remove("light");
  } else {
    root.classList.remove("dark");
    root.classList.add("light");
  }
}

/**
 * Returns the opposite theme for toggling.
 */
export function getNextTheme(currentTheme: Theme): Theme {
  return currentTheme === "dark" ? "light" : "dark";
}
