import type { DependencyNodeRole } from "./graph-mapping";

export interface MiniMapDimensions {
  width: number;
  height: number;
}

export const MINIMAP_DESKTOP_DIMS: MiniMapDimensions = Object.freeze({
  width: 180,
  height: 125,
});

export const MINIMAP_TABLET_DIMS: MiniMapDimensions = Object.freeze({
  width: 155,
  height: 108,
});

export const MINIMAP_MOBILE_DIMS: MiniMapDimensions = Object.freeze({
  width: 130,
  height: 90,
});

/**
 * Resolves responsive MiniMap dimensions based on window viewport width.
 * Desktop (>= 1024px): 180x125
 * Tablet (640px - 1023px): 155x108
 * Mobile (< 640px): 130x90
 */
export function getResponsiveMiniMapDimensions(
  windowWidth?: number
): MiniMapDimensions {
  const width =
    windowWidth !== undefined
      ? windowWidth
      : typeof window !== "undefined"
      ? window.innerWidth
      : undefined;

  if (width === undefined) {
    return MINIMAP_DESKTOP_DIMS;
  }
  if (width < 640) return MINIMAP_MOBILE_DIMS;
  if (width < 1024) return MINIMAP_TABLET_DIMS;
  return MINIMAP_DESKTOP_DIMS;
}

export interface MiniMapThemeColors {
  bgColor: string;
  maskColor: string;
  maskStrokeColor: string;
  maskStrokeWidth: number;
  nodeStrokeColor: string;
  nodeStrokeWidth: number;
  nodeBorderRadius: number;
}

/**
 * Returns theme-appropriate color tokens for the React Flow MiniMap.
 */
export function getMiniMapThemeColors(isDark: boolean): MiniMapThemeColors {
  return {
    bgColor: isDark ? "#0b1120" : "#ffffff",
    maskColor: isDark ? "rgba(11, 17, 32, 0.75)" : "rgba(241, 245, 249, 0.75)",
    maskStrokeColor: isDark ? "#3b82f6" : "#2563eb",
    maskStrokeWidth: 1.5,
    nodeStrokeColor: isDark ? "#1e293b" : "#e2e8f0",
    nodeStrokeWidth: 1,
    nodeBorderRadius: 3,
  };
}

/**
 * Resolves node color on the MiniMap based on dependency role and theme.
 */
export function getMiniMapNodeColor(
  role: DependencyNodeRole | string | undefined,
  isDark: boolean
): string {
  switch (role) {
    case "focal":
      return isDark ? "#3b82f6" : "#2563eb";
    case "dependency":
      return isDark ? "#38bdf8" : "#0284c7";
    case "dependent":
      return isDark ? "#c084fc" : "#9333ea";
    default:
      return isDark ? "#64748b" : "#94a3b8";
  }
}
