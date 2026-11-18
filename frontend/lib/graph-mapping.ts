import type { FileDependencyResponse } from "./types/dependency";

export type DependencyNodeRole = "focal" | "dependency" | "dependent";

export interface GraphNodeData {
  label: string;
  path: string;
  role: DependencyNodeRole;
  isDirect: boolean;
  fileId?: string;
}

export interface GraphNode {
  id: string;
  type?: string;
  position: { x: number; y: number };
  data: GraphNodeData;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  label?: string;
  animated?: boolean;
  style?: Record<string, string | number>;
}

export interface GraphElements {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

/**
 * Transform a verified FileDependencyResponse from the CodeAtlas backend
 * into React Flow nodes and edges with deterministic positioning and identifiers.
 */
export function mapFileDependenciesToGraph(
  details: FileDependencyResponse,
  options?: { includeTransitive?: boolean }
): GraphElements {
  const includeTransitive = options?.includeTransitive ?? false;
  const nodes: GraphNode[] = [];
  const edges: GraphEdge[] = [];

  const focalId = `node-focal-${details.file_id}`;

  // 1. Central Focal Node
  nodes.push({
    id: focalId,
    type: "default",
    position: { x: 350, y: 200 },
    data: {
      label: details.path,
      path: details.path,
      role: "focal",
      isDirect: true,
      fileId: details.file_id,
    },
  });

  // 2. Direct Dependencies (files imported by this file)
  const directDeps = details.dependencies || [];
  directDeps.forEach((depPath, idx) => {
    const depNodeId = `node-dep-${depPath}`;
    const yOffset = 100 + idx * 90;

    nodes.push({
      id: depNodeId,
      type: "default",
      position: { x: 700, y: yOffset },
      data: {
        label: depPath,
        path: depPath,
        role: "dependency",
        isDirect: true,
      },
    });

    edges.push({
      id: `edge-${focalId}-${depNodeId}`,
      source: focalId,
      target: depNodeId,
      label: "imports",
      style: { strokeWidth: 1.5 },
    });
  });

  // 3. Direct Dependents (files that import this file)
  const directDependents = details.dependents || [];
  directDependents.forEach((depntPath, idx) => {
    const depntNodeId = `node-depnt-${depntPath}`;
    const yOffset = 100 + idx * 90;

    nodes.push({
      id: depntNodeId,
      type: "default",
      position: { x: 0, y: yOffset },
      data: {
        label: depntPath,
        path: depntPath,
        role: "dependent",
        isDirect: true,
      },
    });

    edges.push({
      id: `edge-${depntNodeId}-${focalId}`,
      source: depntNodeId,
      target: focalId,
      label: "imports",
      style: { strokeWidth: 1.5 },
    });
  });

  // 4. Optional Transitive Dependencies
  if (includeTransitive) {
    const directDepSet = new Set(directDeps);
    const transitiveOnlyDeps = (details.transitive_dependencies || []).filter(
      (p) => !directDepSet.has(p) && p !== details.path
    );

    transitiveOnlyDeps.forEach((depPath, idx) => {
      const transNodeId = `node-trans-dep-${depPath}`;
      const yOffset = 60 + idx * 80;

      nodes.push({
        id: transNodeId,
        type: "default",
        position: { x: 1050, y: yOffset },
        data: {
          label: depPath,
          path: depPath,
          role: "dependency",
          isDirect: false,
        },
      });

      edges.push({
        id: `edge-${focalId}-${transNodeId}`,
        source: focalId,
        target: transNodeId,
        label: "transitive import",
        style: { strokeDasharray: "4,4", strokeWidth: 1 },
      });
    });

    // Optional Transitive Dependents
    const directDepntSet = new Set(directDependents);
    const transitiveOnlyDependents = (details.transitive_dependents || []).filter(
      (p) => !directDepntSet.has(p) && p !== details.path
    );

    transitiveOnlyDependents.forEach((depntPath, idx) => {
      const transDepntId = `node-trans-depnt-${depntPath}`;
      const yOffset = 60 + idx * 80;

      nodes.push({
        id: transDepntId,
        type: "default",
        position: { x: -350, y: yOffset },
        data: {
          label: depntPath,
          path: depntPath,
          role: "dependent",
          isDirect: false,
        },
      });

      edges.push({
        id: `edge-${transDepntId}-${focalId}`,
        source: transDepntId,
        target: focalId,
        label: "transitive import",
        style: { strokeDasharray: "4,4", strokeWidth: 1 },
      });
    });
  }

  return { nodes, edges };
}
