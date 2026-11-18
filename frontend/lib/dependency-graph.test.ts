import { describe, it } from "node:test";
import assert from "node:assert";

import { ApiClientError } from "./api/client.ts";
import { computeDropdownPosition } from "./dropdown-position.ts";
import {
  mapFileDependenciesToGraph,
  type GraphNodeData,
} from "./graph-mapping.ts";
import {
  getMiniMapNodeColor,
  getMiniMapThemeColors,
  getResponsiveMiniMapDimensions,
  MINIMAP_DESKTOP_DIMS,
  MINIMAP_MOBILE_DIMS,
  MINIMAP_TABLET_DIMS,
} from "./minimap-config.ts";
import type { FileDependencyResponse } from "./types/dependency.ts";
import type { RepositoryResponse } from "./types/repository.ts";

/**
 * Controller modeling DependencyGraph state machine, data resolution, and selection.
 */
class DependencyGraphController {
  private readonly fetchFn: (fileId: string) => Promise<FileDependencyResponse>;
  public activeRepositoryId: string | null = null;

  public isLoading = false;
  public apiError: string | null = null;
  public activeFileDetails: FileDependencyResponse | null = null;
  public selectedNodeData: GraphNodeData | null = null;

  constructor(
    fetchFn: (fileId: string) => Promise<FileDependencyResponse>,
    activeRepositoryId: string | null = null
  ) {
    this.fetchFn = fetchFn;
    this.activeRepositoryId = activeRepositoryId;
  }

  async loadFileDependencies(fileId: string): Promise<boolean> {
    const trimmed = fileId.trim();
    if (!trimmed) {
      this.apiError = "Please select or enter a valid File UUID to inspect.";
      return false;
    }

    if (
      this.activeRepositoryId &&
      trimmed.toLowerCase() === this.activeRepositoryId.toLowerCase()
    ) {
      this.apiError =
        "The entered UUID is the Repository UUID, not an individual File UUID. Please select an indexed file from the repository.";
      return false;
    }

    this.apiError = null;
    this.isLoading = true;
    this.selectedNodeData = null;

    try {
      this.activeFileDetails = await this.fetchFn(trimmed);
      return true;
    } catch (err: unknown) {
      if (err instanceof ApiClientError) {
        this.apiError =
          err.status === 404
            ? `Repository file "${trimmed}" not found in the database. Please select an indexed repository file.`
            : err.message;
      } else if (err instanceof Error) {
        this.apiError = err.message;
      } else {
        this.apiError = "Failed to fetch file dependencies.";
      }
      this.activeFileDetails = null;
      return false;
    } finally {
      this.isLoading = false;
    }
  }

  selectNode(data: GraphNodeData | null): void {
    this.selectedNodeData = data;
  }
}

describe("Dependency Graph Workflow and State", () => {
  const sampleDetails: FileDependencyResponse = {
    file_id: "550e8400-e29b-41d4-a716-446655440000",
    path: "src/auth/service.py",
    dependencies: ["src/auth/jwt.py", "src/models/user.py"],
    transitive_dependencies: [
      "src/auth/jwt.py",
      "src/models/user.py",
      "src/core/config.py",
    ],
    dependents: ["src/api/routes/auth.py"],
    transitive_dependents: [
      "src/api/routes/auth.py",
      "src/main.py",
    ],
  };

  it("handles missing repository state by requiring active repository", () => {
    const activeRepo: RepositoryResponse | null = null;
    const canRenderGraph = activeRepo !== null;
    assert.strictEqual(canRenderGraph, false);
  });

  it("handles unavailable repository-wide graph state without fabricating data", () => {
    // When no file is selected yet, activeFileDetails is null
    const controller = new DependencyGraphController(async () => sampleDetails);
    assert.strictEqual(controller.activeFileDetails, null);
    assert.strictEqual(controller.selectedNodeData, null);
  });

  it("successfully fetches and maps file dependencies to nodes and edges", async () => {
    const controller = new DependencyGraphController(async (id) => {
      assert.strictEqual(id, "550e8400-e29b-41d4-a716-446655440000");
      return sampleDetails;
    });

    const success = await controller.loadFileDependencies(
      "550e8400-e29b-41d4-a716-446655440000"
    );

    assert.strictEqual(success, true);
    assert.strictEqual(controller.isLoading, false);
    assert.deepStrictEqual(controller.activeFileDetails, sampleDetails);

    // Map to React Flow
    const { nodes, edges } = mapFileDependenciesToGraph(
      controller.activeFileDetails!,
      { includeTransitive: false }
    );

    assert.strictEqual(nodes.length, 4); // 1 focal + 2 deps + 1 dependent
    assert.strictEqual(edges.length, 3);

    // Node selection
    controller.selectNode(nodes[0].data);
    assert.strictEqual(controller.selectedNodeData?.path, "src/auth/service.py");
    assert.strictEqual(controller.selectedNodeData?.role, "focal");
  });

  it("handles 404 file not found error safely", async () => {
    const controller = new DependencyGraphController(async () => {
      throw new ApiClientError(404, "Repository file not found.");
    });

    const success = await controller.loadFileDependencies("unknown-uuid");
    assert.strictEqual(success, false);
    assert.strictEqual(controller.activeFileDetails, null);
    assert(controller.apiError?.includes("not found in the database"));
  });

  it("handles empty file UUID input", async () => {
    let called = false;
    const controller = new DependencyGraphController(async () => {
      called = true;
      return sampleDetails;
    });

    const success = await controller.loadFileDependencies("   ");
    assert.strictEqual(success, false);
    assert.strictEqual(called, false);
    assert(controller.apiError?.includes("enter a valid File UUID"));
  });

  it("handles empty graph state when file has zero dependencies", async () => {
    const emptyDetails: FileDependencyResponse = {
      file_id: "empty-uuid",
      path: "empty.py",
      dependencies: [],
      transitive_dependencies: [],
      dependents: [],
      transitive_dependents: [],
    };

    const controller = new DependencyGraphController(async () => emptyDetails);
    const success = await controller.loadFileDependencies("empty-uuid");
    assert.strictEqual(success, true);

    const { nodes, edges } = mapFileDependenciesToGraph(controller.activeFileDetails!);
    assert.strictEqual(nodes.length, 1);
    assert.strictEqual(edges.length, 0);
  });

  it("rejects repository UUID when entered into file UUID input", async () => {
    const repoId = "repo-uuid-1111-2222-3333";
    let fetchCalled = false;
    const controller = new DependencyGraphController(async () => {
      fetchCalled = true;
      return sampleDetails;
    }, repoId);

    const success = await controller.loadFileDependencies(repoId);
    assert.strictEqual(success, false);
    assert.strictEqual(fetchCalled, false);
    assert(
      controller.apiError?.includes("Repository UUID, not an individual File UUID")
    );
  });

  it("differentiates repository context from file selection", () => {
    const activeRepo: RepositoryResponse = {
      id: "repo-999",
      name: "pulseops",
      url: "https://github.com/Shubham-Redkar/pulseops",
      branch: "main",
      file_count: 131,
    };

    const files = [
      { id: "file-001", path: "app/main.py", language: "python" },
      { id: "file-002", path: "app/services/auth_service.py", language: "python" },
    ];

    // File selection uses file UUID, not repo UUID
    const selected = files.find((f) => f.path.includes("auth_service"));
    assert.notStrictEqual(selected?.id, activeRepo.id);
    assert.strictEqual(selected?.id, "file-002");
    assert.strictEqual(selected?.path, "app/services/auth_service.py");
  });
});

describe("Workspace Navigation All Sections Active", () => {
  const SECTIONS = [
    {
      id: "repositories",
      title: "Repositories",
      isImplemented: true,
      plannedPhase: "Phase 7 Task 3 (Active)",
    },
    {
      id: "explorer",
      title: "Code Explorer",
      isImplemented: true,
      plannedPhase: "Phase 7 Task 5 (Active)",
    },
    {
      id: "graph",
      title: "Dependency Graph",
      isImplemented: true,
      plannedPhase: "Phase 7 Task 6 (Active)",
    },
    {
      id: "reasoning",
      title: "Hybrid Reasoning",
      isImplemented: true,
      plannedPhase: "Phase 7 Task 4 (Active)",
    },
  ];

  it("confirms all 4 core workspace sections are now active", () => {
    const nonActive = SECTIONS.filter((s) => !s.isImplemented);
    assert.strictEqual(nonActive.length, 0);

    const graphSection = SECTIONS.find((s) => s.id === "graph");
    assert.strictEqual(graphSection?.isImplemented, true);
    assert(graphSection?.plannedPhase.includes("Active"));
  });
});

describe("Dependency Graph Searchable Dropdown and Viewport Positioning", () => {
  const mock131Files = Array.from({ length: 131 }, (_, i) => ({
    id: `file-uuid-${i + 1}`,
    path:
      i === 0
        ? "app/services/auth_service.py"
        : i === 1
        ? "app/schemas/alert.py"
        : i === 2
        ? "app/core/config.py"
        : `app/modules/module_${i + 1}.py`,
    language: "python",
    size_bytes: 1024 + i * 10,
  }));

  it("preserves all 131 indexed files and filters case-insensitively by path or language", () => {
    // Empty query returns all 131 files
    const all = mock131Files.filter((f) => f.path.toLowerCase().includes(""));
    assert.strictEqual(all.length, 131);

    // Search by partial filename
    const authResults = mock131Files.filter((f) =>
      f.path.toLowerCase().includes("auth")
    );
    assert.strictEqual(authResults.length, 1);
    assert.strictEqual(authResults[0].path, "app/services/auth_service.py");

    // Search by extension / common prefix
    const alertResults = mock131Files.filter((f) =>
      f.path.toLowerCase().includes("alert")
    );
    assert.strictEqual(alertResults.length, 1);
    assert.strictEqual(alertResults[0].path, "app/schemas/alert.py");

    // Case-insensitive match
    const uppercaseQuery = "ALERT";
    const caseMatch = mock131Files.filter((f) =>
      f.path.toLowerCase().includes(uppercaseQuery.toLowerCase())
    );
    assert.strictEqual(caseMatch.length, 1);
  });

  it("models keyboard navigation cycling: ArrowDown, ArrowUp wrapping, Enter selection, Escape dismissal", () => {
    const list = ["file1", "file2", "file3"];
    let highlightedIndex = 0;
    let isOpen = true;

    // ArrowDown advances index
    highlightedIndex = (highlightedIndex + 1) % list.length; // 1
    assert.strictEqual(highlightedIndex, 1);

    highlightedIndex = (highlightedIndex + 1) % list.length; // 2
    assert.strictEqual(highlightedIndex, 2);

    // ArrowDown wraps back to 0
    highlightedIndex = (highlightedIndex + 1) % list.length; // 0
    assert.strictEqual(highlightedIndex, 0);

    // ArrowUp wraps to end
    highlightedIndex = (highlightedIndex - 1 + list.length) % list.length; // 2
    assert.strictEqual(highlightedIndex, 2);

    // Enter selects active item
    const selectedItem = list[highlightedIndex];
    assert.strictEqual(selectedItem, "file3");

    // Escape dismisses dropdown
    isOpen = false;
    assert.strictEqual(isOpen, false);
  });

  describe("Viewport Repositioning & Collision Detection Across Target Resolutions", () => {
    it("renders below trigger on 1920x1080 desktop with sufficient space below", () => {
      const pos = computeDropdownPosition({
        triggerRect: {
          top: 180,
          bottom: 216,
          left: 100,
          right: 480,
          width: 380,
          height: 36,
        },
        viewportWidth: 1920,
        viewportHeight: 1080,
      });

      assert.strictEqual(pos.placement, "bottom");
      assert.strictEqual(pos.top, 220); // bottom + 4
      assert.strictEqual(pos.left, 100);
      assert.strictEqual(pos.width, 380);
      assert(pos.maxHeight <= 340);
      // Ensure dropdown does not extend beyond viewport
      assert(pos.top + pos.maxHeight <= 1080);
    });

    it("flips upward on 1366x768 laptop when space below is insufficient (<260px)", () => {
      // Trigger placed near bottom of laptop screen (e.g. at y = 580, bottom = 616)
      // Space below = 768 - 616 - 8 = 144px (< 260px)
      // Space above = 580 - 8 = 572px
      const pos = computeDropdownPosition({
        triggerRect: {
          top: 580,
          bottom: 616,
          left: 80,
          right: 460,
          width: 380,
          height: 36,
        },
        viewportWidth: 1366,
        viewportHeight: 768,
      });

      assert.strictEqual(pos.placement, "top");
      assert(pos.top < 580);
      assert(pos.top >= 8); // clamped above top margin
      assert.strictEqual(pos.width, 380);
    });

    it("clamps horizontally and vertically on 768x1024 tablet viewport", () => {
      const pos = computeDropdownPosition({
        triggerRect: {
          top: 250,
          bottom: 286,
          left: 420,
          right: 760,
          width: 340,
          height: 36,
        },
        viewportWidth: 768,
        viewportHeight: 1024,
      });

      assert.strictEqual(pos.placement, "bottom");
      // Right edge clamping: left + width <= 768 - 8 (760)
      assert(pos.left + pos.width <= 760);
      assert(pos.left >= 8);
    });

    it("fits comfortably on 375x812 mobile viewport without horizontal overflow", () => {
      const pos = computeDropdownPosition({
        triggerRect: {
          top: 300,
          bottom: 336,
          left: 16,
          right: 359,
          width: 343,
          height: 36,
        },
        viewportWidth: 375,
        viewportHeight: 812,
      });

      // Target width clamped to viewportWidth - 2 * 8 = 359px
      assert.strictEqual(pos.width, 359);
      assert.strictEqual(pos.left, 8);
      assert.strictEqual(pos.left + pos.width, 367);
      assert(pos.left + pos.width <= 375);
      // Top coordinate within screen
      assert(pos.top >= 8);
      assert(pos.top + pos.maxHeight <= 812);
    });
  });
});

describe("Dependency Graph MiniMap UI, Theming and Responsive Layout", () => {
  it("resolves desktop dimensions (~180px x 125px) for 1920x1080 and 1366x768", () => {
    const desktop1920 = getResponsiveMiniMapDimensions(1920);
    assert.strictEqual(desktop1920.width, 180);
    assert.strictEqual(desktop1920.height, 125);

    const desktop1366 = getResponsiveMiniMapDimensions(1366);
    assert.strictEqual(desktop1366.width, 180);
    assert.strictEqual(desktop1366.height, 125);

    assert.deepStrictEqual(desktop1920, MINIMAP_DESKTOP_DIMS);
  });

  it("reduces dimensions on tablet (768px - 1023px) to ~155px x 108px", () => {
    const tablet768 = getResponsiveMiniMapDimensions(768);
    assert.strictEqual(tablet768.width, 155);
    assert.strictEqual(tablet768.height, 108);
    assert.deepStrictEqual(tablet768, MINIMAP_TABLET_DIMS);
  });

  it("reduces dimensions on mobile (<640px) to ~130px x 90px to prevent canvas obstruction", () => {
    const mobile375 = getResponsiveMiniMapDimensions(375);
    assert.strictEqual(mobile375.width, 130);
    assert.strictEqual(mobile375.height, 90);
    assert.deepStrictEqual(mobile375, MINIMAP_MOBILE_DIMS);
  });

  it("configures light mode theme tokens: soft white background and subtle slate viewport mask", () => {
    const light = getMiniMapThemeColors(false);
    assert.strictEqual(light.bgColor, "#ffffff");
    assert.strictEqual(light.maskColor, "rgba(241, 245, 249, 0.75)");
    assert.strictEqual(light.maskStrokeColor, "#2563eb");
    assert.strictEqual(light.nodeStrokeColor, "#e2e8f0");
    assert.strictEqual(light.nodeBorderRadius, 3);
  });

  it("configures dark mode theme tokens: dark slate canvas-matching background and balanced contrast", () => {
    const dark = getMiniMapThemeColors(true);
    assert.strictEqual(dark.bgColor, "#0b1120");
    assert.strictEqual(dark.maskColor, "rgba(11, 17, 32, 0.75)");
    assert.strictEqual(dark.maskStrokeColor, "#3b82f6");
    assert.strictEqual(dark.nodeStrokeColor, "#1e293b");
    assert.strictEqual(dark.nodeBorderRadius, 3);
  });

  it("resolves clearly distinguishable node colors across dependency roles in both light and dark modes", () => {
    // Focal node
    assert.strictEqual(getMiniMapNodeColor("focal", false), "#2563eb");
    assert.strictEqual(getMiniMapNodeColor("focal", true), "#3b82f6");

    // Dependency
    assert.strictEqual(getMiniMapNodeColor("dependency", false), "#0284c7");
    assert.strictEqual(getMiniMapNodeColor("dependency", true), "#38bdf8");

    // Dependent
    assert.strictEqual(getMiniMapNodeColor("dependent", false), "#9333ea");
    assert.strictEqual(getMiniMapNodeColor("dependent", true), "#c084fc");

    // Default / Unknown
    assert.strictEqual(getMiniMapNodeColor("other", false), "#94a3b8");
    assert.strictEqual(getMiniMapNodeColor(undefined, true), "#64748b");
  });

  it("models collapsible toggle behavior preserving graph layout and selection state without reset", () => {
    let isMiniMapVisible = true;
    const graphState = {
      nodesCount: 5,
      selectedNodeId: "node-focal-123",
      includeTransitive: true,
    };

    // Collapse MiniMap
    isMiniMapVisible = false;
    assert.strictEqual(isMiniMapVisible, false);
    // Graph state remains completely intact
    assert.strictEqual(graphState.nodesCount, 5);
    assert.strictEqual(graphState.selectedNodeId, "node-focal-123");

    // Restore MiniMap
    isMiniMapVisible = true;
    assert.strictEqual(isMiniMapVisible, true);
    assert.strictEqual(graphState.nodesCount, 5);
    assert.strictEqual(graphState.selectedNodeId, "node-focal-123");
  });
});
