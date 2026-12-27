// Swiping in from the left edge of the screen opens the set's song list in full screen. These are the
// decisions, kept free of the DOM so they can be tested; PreviewPanel.vue feeds them the finger.

/** How close to the left edge (px) a finger has to start for its swipe to open the list. */
export const EDGE_WIDTH = 24

/** Whether a finger that went down at `x` (px from the window's left side) starts an edge swipe. */
export function startsAtEdge(x: number): boolean {
  return x >= 0 && x <= EDGE_WIDTH
}

export interface EdgeSwipeEnd {
  dx: number // px, positive = finger moved right (into the screen)
  ms: number // how long the finger was down
  drawerWidth: number // width of the open list
}

/**
 * Whether a finished swipe opens the list (true) or lets it slide back (false): a drag past a third
 * of the list's width, or a short quick flick to the right.
 */
export function edgeSwipeOpens({ dx, ms, drawerWidth }: EdgeSwipeEnd): boolean {
  if (dx <= 0) return false
  const far = dx >= drawerWidth / 3
  const flick = dx >= 30 && dx / Math.max(ms, 1) >= 0.4
  return far || flick
}

/** How much of the list shows (0 to 1) while the finger pulls it in. */
export function drawerProgress(dx: number, drawerWidth: number): number {
  if (drawerWidth <= 0) return 0
  return Math.min(1, Math.max(0, dx / drawerWidth))
}
