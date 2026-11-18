import { describe, it } from "node:test";
import assert from "node:assert";

import { mapFileDependenciesToGraph } from "./graph-mapping.ts";
import type { FileDependencyResponse } from "./types/dependency.ts";

describe("React Flow Graph Mapping", () => {
  const sampleFixture: FileDependencyResponse = {
    file_id: "550e8400-e29b-41d4-a716-446655440000",
    path: "src/main.py",
    dependencies: ["src/helpers.py", "src/config.py"],
    transitive_dependencies: ["src/helpers.py", "src/config.py", "src/utils.py"],
    dependents: ["src/cli.py"],
    transitive_dependents: ["src/cli.py", "src/app.py"],
  };

  it("maps focal file, direct dependencies, and direct dependents to nodes and edges", () => {
    const { nodes, edges } = mapFileDependenciesToGraph(sampleFixture, {
      includeTransitive: false,
    });

    // 1 focal + 2 dependencies + 1 dependent = 4 nodes
    assert.strictEqual(nodes.length, 4);
    // 2 dependency edges + 1 dependent edge = 3 edges
    assert.strictEqual(edges.length, 3);

    // Verify focal node
    const focalNode = nodes.find((n) => n.data.role === "focal");
    assert(focalNode);
    assert.strictEqual(focalNode.data.path, "src/main.py");
    assert.strictEqual(focalNode.data.fileId, "550e8400-e29b-41d4-a716-446655440000");

    // Verify dependency nodes
    const depNodes = nodes.filter((n) => n.data.role === "dependency");
    assert.strictEqual(depNodes.length, 2);
    assert(depNodes.some((n) => n.data.path === "src/helpers.py"));
    assert(depNodes.some((n) => n.data.path === "src/config.py"));

    // Verify dependent nodes
    const dependentNodes = nodes.filter((n) => n.data.role === "dependent");
    assert.strictEqual(dependentNodes.length, 1);
    assert.strictEqual(dependentNodes[0].data.path, "src/cli.py");

    // Verify edge directions
    // focal -> dependency
    const helperEdge = edges.find((e) => e.target === "node-dep-src/helpers.py");
    assert(helperEdge);
    assert.strictEqual(helperEdge.source, focalNode.id);
    assert.strictEqual(helperEdge.label, "imports");

    // dependent -> focal
    const cliEdge = edges.find((e) => e.source === "node-depnt-src/cli.py");
    assert(cliEdge);
    assert.strictEqual(cliEdge.target, focalNode.id);
    assert.strictEqual(cliEdge.label, "imports");
  });

  it("includes transitive dependencies and dependents when toggled on", () => {
    const { nodes, edges } = mapFileDependenciesToGraph(sampleFixture, {
      includeTransitive: true,
    });

    // 1 focal + 2 direct deps + 1 trans dep ("src/utils.py") + 1 direct depnt + 1 trans depnt ("src/app.py") = 6 nodes
    assert.strictEqual(nodes.length, 6);
    assert.strictEqual(edges.length, 5);

    const transDep = nodes.find((n) => n.data.path === "src/utils.py");
    assert(transDep);
    assert.strictEqual(transDep.data.isDirect, false);

    const transDepnt = nodes.find((n) => n.data.path === "src/app.py");
    assert(transDepnt);
    assert.strictEqual(transDepnt.data.isDirect, false);
  });

  it("handles isolated files with zero dependencies and dependents", () => {
    const isolatedFixture: FileDependencyResponse = {
      file_id: "isolated-123",
      path: "standalone.py",
      dependencies: [],
      transitive_dependencies: [],
      dependents: [],
      transitive_dependents: [],
    };

    const { nodes, edges } = mapFileDependenciesToGraph(isolatedFixture);
    assert.strictEqual(nodes.length, 1);
    assert.strictEqual(edges.length, 0);
    assert.strictEqual(nodes[0].data.path, "standalone.py");
  });
});
