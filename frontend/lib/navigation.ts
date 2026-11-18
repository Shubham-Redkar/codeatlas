export type WorkspaceSection =
  | "repositories"
  | "explorer"
  | "graph"
  | "reasoning";

export interface NavItemConfig {
  id: WorkspaceSection;
  title: string;
  description: string;
  iconName: "FolderGit2" | "FileCode2" | "GitFork" | "Search";
}

export const WORKSPACE_NAV_CONFIG: NavItemConfig[] = [
  {
    id: "repositories",
    title: "Repositories",
    description: "Codebase ingestion & AST indexing",
    iconName: "FolderGit2",
  },
  {
    id: "explorer",
    title: "Code Explorer",
    description: "Monaco viewer & symbol intelligence",
    iconName: "FileCode2",
  },
  {
    id: "graph",
    title: "Dependency Graph",
    description: "File-level import & topology visualization",
    iconName: "GitFork",
  },
  {
    id: "reasoning",
    title: "Hybrid Reasoning",
    description: "Dense vector retrieval & verified citations",
    iconName: "Search",
  },
];
