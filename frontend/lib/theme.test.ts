import { describe, it } from "node:test";
import assert from "node:assert";

import {
  THEME_STORAGE_KEY,
  resolveTheme,
  applyThemeToDocument,
  getNextTheme,
} from "./theme.ts";

describe("Theme Management Logic", () => {
  it("exports correct storage key", () => {
    assert.strictEqual(THEME_STORAGE_KEY, "codeatlas-theme");
  });

  it("resolves stored theme when explicitly dark or light", () => {
    assert.strictEqual(resolveTheme("dark", false), "dark");
    assert.strictEqual(resolveTheme("light", true), "light");
  });

  it("falls back to system preference when stored value is missing or invalid", () => {
    assert.strictEqual(resolveTheme(null, true), "dark");
    assert.strictEqual(resolveTheme(null, false), "light");
    assert.strictEqual(resolveTheme(undefined, true), "dark");
    assert.strictEqual(resolveTheme(undefined, false), "light");
    assert.strictEqual(resolveTheme("invalid-theme", true), "dark");
    assert.strictEqual(resolveTheme("invalid-theme", false), "light");
  });

  it("defaults to dark when neither stored theme nor system preference is available", () => {
    assert.strictEqual(resolveTheme(null, undefined), "dark");
    assert.strictEqual(resolveTheme(undefined, undefined), "dark");
  });

  it("toggles between dark and light themes accurately", () => {
    assert.strictEqual(getNextTheme("dark"), "light");
    assert.strictEqual(getNextTheme("light"), "dark");
  });

  it("applies theme classes to document element mock", () => {
    const classes = new Set<string>();
    const mockDocument = {
      documentElement: {
        classList: {
          add: (cls: string) => classes.add(cls),
          remove: (cls: string) => classes.delete(cls),
          contains: (cls: string) => classes.has(cls),
        },
      },
    } as unknown as Document;

    // Apply dark theme
    applyThemeToDocument("dark", mockDocument);
    assert.strictEqual(classes.has("dark"), true);
    assert.strictEqual(classes.has("light"), false);

    // Apply light theme
    applyThemeToDocument("light", mockDocument);
    assert.strictEqual(classes.has("light"), true);
    assert.strictEqual(classes.has("dark"), false);
  });

  it("safely handles null or undefined document in SSR mode", () => {
    assert.doesNotThrow(() => {
      applyThemeToDocument("dark", null);
      applyThemeToDocument("light", undefined);
    });
  });
});
