"use client";

import * as React from "react";
import { Moon, Sun } from "lucide-react";

import { useTheme } from "./theme-provider";

export interface ThemeToggleProps {
  className?: string;
  variant?: "pill" | "icon";
}

export function ThemeToggle({ className, variant = "pill" }: ThemeToggleProps) {
  const { theme, setTheme, toggleTheme } = useTheme();
  const isDark = theme === "dark";

  // Icon-only compact variant for constrained spaces
  if (variant === "icon") {
    return (
      <button
        type="button"
        onClick={toggleTheme}
        className={`relative inline-flex h-8 w-8 items-center justify-center rounded-lg border border-border bg-background shadow-2xs hover:bg-muted/80 text-foreground transition-colors cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-primary/40 ${className ?? ""}`}
        aria-label={isDark ? "Switch to light theme" : "Switch to dark theme"}
        title={isDark ? "Switch to light theme" : "Switch to dark theme"}
      >
        {isDark ? (
          <Sun className="h-4 w-4 text-amber-400 transition-transform duration-300 hover:rotate-45" />
        ) : (
          <Moon className="h-4 w-4 text-primary transition-transform duration-300 hover:-rotate-12" />
        )}
      </button>
    );
  }

  // Premium pill-shaped Light/Dark dual selector
  return (
    <div
      role="radiogroup"
      aria-label="Theme selection"
      className={`inline-flex items-center p-0.5 rounded-full border border-border/80 bg-muted/70 dark:bg-[#111C30] dark:border-[#26364D] backdrop-blur-xs shadow-2xs transition-colors duration-200 select-none ${className ?? ""}`}
    >
      {/* Light Option */}
      <button
        type="button"
        role="radio"
        aria-checked={!isDark}
        onClick={() => setTheme("light")}
        className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs transition-all duration-200 cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-primary/40 ${
          !isDark
            ? "bg-background text-foreground shadow-subtle border border-border/70 font-semibold"
            : "text-muted-foreground hover:text-foreground hover:bg-muted/40 font-medium"
        }`}
        aria-label="Light theme"
      >
        <Sun
          className={`h-3.5 w-3.5 transition-transform duration-200 ${
            !isDark ? "text-amber-500 scale-105" : "text-muted-foreground"
          }`}
        />
        <span>Light</span>
      </button>

      {/* Dark Option */}
      <button
        type="button"
        role="radio"
        aria-checked={isDark}
        onClick={() => setTheme("dark")}
        className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs transition-all duration-200 cursor-pointer outline-none focus-visible:ring-2 focus-visible:ring-primary/40 ${
          isDark
            ? "bg-[#172338] text-blue-300 shadow-subtle border border-[#26364D] font-semibold"
            : "text-muted-foreground hover:text-foreground hover:bg-muted/40 font-medium"
        }`}
        aria-label="Dark theme"
      >
        <Moon
          className={`h-3.5 w-3.5 transition-transform duration-200 ${
            isDark ? "text-blue-400 scale-105" : "text-muted-foreground"
          }`}
        />
        <span>Dark</span>
      </button>
    </div>
  );
}
