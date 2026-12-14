export type WorkspaceSection =
  | "repositories"
  | "explorer"
  | "graph"
  | "reasoning"
  | "settings";

export interface NavItemConfig {
  id: WorkspaceSection;
  title: string;
  description: string;
  iconName: "FolderGit2" | "FileCode2" | "GitFork" | "Search" | "Settings";
}

export const SETTINGS_NAV_ITEM: NavItemConfig = {
  id: "settings",
  title: "Account Settings",
  description: "Profile, password & sign-in methods",
  iconName: "Settings",
};

export const WORKSPACE_NAV_CONFIG: NavItemConfig[] = [
  {
    id: "repositories",
    title: "Repositories",
    description: "Ingestion & symbol indexing",
    iconName: "FolderGit2",
  },
  {
    id: "explorer",
    title: "Code Explorer",
    description: "Monaco viewer & symbols",
    iconName: "FileCode2",
  },
  {
    id: "graph",
    title: "Dependency Graph",
    description: "File import topologies",
    iconName: "GitFork",
  },
  {
    id: "reasoning",
    title: "Hybrid Reasoning",
    description: "AI queries & citations",
    iconName: "Search",
  },
];
