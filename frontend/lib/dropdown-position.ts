export interface ViewportRect {
  top: number;
  bottom: number;
  left: number;
  right: number;
  width: number;
  height: number;
}

export interface DropdownPositionResult {
  top: number;
  left: number;
  width: number;
  maxHeight: number;
  placement: "bottom" | "top";
}

/**
 * Computes viewport-aware fixed coordinates and dimensions for the portal dropdown,
 * handling collision avoidance (flipping upward when space below is constrained)
 * and horizontal edge clamping across responsive viewports (mobile, tablet, desktop).
 */
export function computeDropdownPosition({
  triggerRect,
  viewportWidth,
  viewportHeight,
  preferredMaxHeight = 340,
  minDropdownHeight = 160,
  flipThreshold = 260,
  margin = 8,
}: {
  triggerRect: ViewportRect;
  viewportWidth: number;
  viewportHeight: number;
  preferredMaxHeight?: number;
  minDropdownHeight?: number;
  flipThreshold?: number;
  margin?: number;
}): DropdownPositionResult {
  const spaceBelow = viewportHeight - triggerRect.bottom - margin;
  const spaceAbove = triggerRect.top - margin;

  // Reposition above when space below is insufficient and space above is greater
  const placement: "bottom" | "top" =
    spaceBelow < flipThreshold && spaceAbove > spaceBelow ? "top" : "bottom";

  const availableHeight = placement === "top" ? spaceAbove : spaceBelow;
  const maxHeight = Math.min(
    preferredMaxHeight,
    Math.max(minDropdownHeight, availableHeight)
  );

  const top =
    placement === "top"
      ? Math.max(margin, triggerRect.top - maxHeight - 4)
      : triggerRect.bottom + 4;

  // Mobile & desktop width bounds
  const targetWidth = Math.min(
    Math.max(triggerRect.width, 360),
    viewportWidth - 2 * margin
  );

  let left = triggerRect.left;
  if (left + targetWidth > viewportWidth - margin) {
    left = Math.max(margin, viewportWidth - targetWidth - margin);
  }
  if (left < margin) {
    left = margin;
  }

  return {
    top,
    left,
    width: targetWidth,
    maxHeight,
    placement,
  };
}
