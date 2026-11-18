/**
 * Backend connection status types and display configurations.
 */

export type BackendConnectionStatus = "connecting" | "connected" | "disconnected";

export interface BackendStatusDisplayConfig {
  status: BackendConnectionStatus;
  prefix: string;
  label: string;
  fullLabel: string;
  dotClass: string;
  tooltip: string;
}

/**
 * Returns user-friendly presentation configurations for backend connection states.
 * Ensures internal routing details (e.g. /api/backend) are never exposed to users.
 */
export function getBackendStatusConfig(
  status: BackendConnectionStatus
): BackendStatusDisplayConfig {
  switch (status) {
    case "connected":
      return {
        status: "connected",
        prefix: "Backend ",
        label: "Connected",
        fullLabel: "Backend Connected",
        dotClass: "h-2 w-2 rounded-full bg-emerald-500 shrink-0",
        tooltip: "Backend API service is operational and reachable.",
      };
    case "disconnected":
      return {
        status: "disconnected",
        prefix: "",
        label: "Offline",
        fullLabel: "Offline",
        dotClass: "h-2 w-2 rounded-full bg-neutral-400 dark:bg-neutral-500 shrink-0",
        tooltip: "Backend service is unreachable. Verify the backend server is running.",
      };
    case "connecting":
    default:
      return {
        status: "connecting",
        prefix: "",
        label: "Connecting...",
        fullLabel: "Connecting...",
        dotClass: "h-2 w-2 rounded-full bg-amber-500 animate-pulse shrink-0",
        tooltip: "Checking connectivity to backend API service...",
      };
  }
}
