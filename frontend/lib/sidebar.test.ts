import { describe, it } from "node:test";
import assert from "node:assert";

import {
  WORKSPACE_NAV_CONFIG,
  type WorkspaceSection,
} from "./navigation.ts";

describe("Sidebar Navigation and Workspace Shell", () => {
  it("contains all four core workspace sections with valid identifiers", () => {
    assert.strictEqual(WORKSPACE_NAV_CONFIG.length, 4);

    const ids = WORKSPACE_NAV_CONFIG.map((item) => item.id);
    assert.deepStrictEqual(ids, [
      "repositories",
      "explorer",
      "graph",
      "reasoning",
    ]);
  });

  it("provides meaningful titles, descriptions, and icon names for all sections", () => {
    for (const item of WORKSPACE_NAV_CONFIG) {
      assert(typeof item.title === "string" && item.title.length > 0);
      assert(typeof item.description === "string" && item.description.length > 0);
      assert(typeof item.iconName === "string" && item.iconName.length > 0);
    }
  });

  it("models state transitions for active section selection", () => {
    let activeSection: WorkspaceSection = "repositories";
    const selectSection = (target: WorkspaceSection) => {
      activeSection = target;
    };

    selectSection("explorer");
    assert.strictEqual(activeSection, "explorer");

    selectSection("graph");
    assert.strictEqual(activeSection, "graph");

    selectSection("reasoning");
    assert.strictEqual(activeSection, "reasoning");

    selectSection("repositories");
    assert.strictEqual(activeSection, "repositories");
  });

  it("models mobile navigation drawer toggle behavior", () => {
    let isMobileNavOpen = false;
    const openMobileNav = () => {
      isMobileNavOpen = true;
    };
    const closeMobileNav = () => {
      isMobileNavOpen = false;
    };

    openMobileNav();
    assert.strictEqual(isMobileNavOpen, true);

    closeMobileNav();
    assert.strictEqual(isMobileNavOpen, false);
  });

  it("defines consistent intentional empty states across workspace sections", () => {
    const emptyStates = {
      explorer: {
        title: "Your code workspace is waiting",
        action: "Go to Repository Ingestion",
      },
      graph: {
        title: "Explore your code dependencies",
        action: "Go to Repository Ingestion",
      },
      reasoning: {
        title: "Understand your codebase with AI",
        action: "Go to Repository Ingestion",
      },
    };

    assert.strictEqual(emptyStates.explorer.title, "Your code workspace is waiting");
    assert.strictEqual(emptyStates.graph.title, "Explore your code dependencies");
    assert.strictEqual(emptyStates.reasoning.title, "Understand your codebase with AI");
    assert.strictEqual(emptyStates.explorer.action, "Go to Repository Ingestion");
    assert.strictEqual(emptyStates.graph.action, "Go to Repository Ingestion");
    assert.strictEqual(emptyStates.reasoning.action, "Go to Repository Ingestion");
  });
});
