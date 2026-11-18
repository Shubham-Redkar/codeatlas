"use client";

import * as React from "react";
import {
  type Theme,
  THEME_STORAGE_KEY,
  resolveTheme,
  applyThemeToDocument,
  getNextTheme,
} from "@/lib/theme";

export interface ThemeContextValue {
  theme: Theme;
  setTheme: (theme: Theme) => void;
  toggleTheme: () => void;
}

const ThemeContext = React.createContext<ThemeContextValue>({
  theme: "dark",
  setTheme: () => {},
  toggleTheme: () => {},
});

// External store subscription for zero-cascade React 19 theme state
const listeners = new Set<() => void>();

function notifyThemeListeners() {
  for (const listener of listeners) {
    listener();
  }
}

function subscribeTheme(listener: () => void) {
  listeners.add(listener);
  if (typeof window !== "undefined") {
    window.addEventListener("storage", listener);
    try {
      const media = window.matchMedia("(prefers-color-scheme: dark)");
      media.addEventListener("change", listener);
      return () => {
        listeners.delete(listener);
        window.removeEventListener("storage", listener);
        media.removeEventListener("change", listener);
      };
    } catch {
      // Media listener fallback
    }
    return () => {
      listeners.delete(listener);
      window.removeEventListener("storage", listener);
    };
  }
  return () => {
    listeners.delete(listener);
  };
}

function getThemeSnapshot(): Theme {
  if (typeof window === "undefined") {
    return "dark";
  }
  try {
    const stored = localStorage.getItem(THEME_STORAGE_KEY);
    const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
    return resolveTheme(stored, prefersDark);
  } catch {
    return "dark";
  }
}

function getServerThemeSnapshot(): Theme {
  return "dark";
}

export function ThemeProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const theme = React.useSyncExternalStore(
    subscribeTheme,
    getThemeSnapshot,
    getServerThemeSnapshot
  );

  // Synchronize document classes with external theme snapshot
  React.useEffect(() => {
    applyThemeToDocument(theme);
  }, [theme]);

  const setTheme = React.useCallback((nextTheme: Theme) => {
    try {
      localStorage.setItem(THEME_STORAGE_KEY, nextTheme);
      applyThemeToDocument(nextTheme);
    } catch {
      // Ignore storage errors in private browsing / sandboxes
    }
    notifyThemeListeners();
  }, []);

  const toggleTheme = React.useCallback(() => {
    const current = getThemeSnapshot();
    const next = getNextTheme(current);
    try {
      localStorage.setItem(THEME_STORAGE_KEY, next);
      applyThemeToDocument(next);
    } catch {
      // Ignore storage errors
    }
    notifyThemeListeners();
  }, []);

  const value = React.useMemo(
    () => ({
      theme,
      setTheme,
      toggleTheme,
    }),
    [theme, setTheme, toggleTheme]
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  return React.useContext(ThemeContext);
}
