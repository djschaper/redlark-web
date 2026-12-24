// Swiping sideways on the song view to step through the set. These are the decisions, kept free of
// the DOM so they can be tested; PreviewPanel.vue feeds them the finger's movement.

/** How far (px) a finger moves before we decide whether the gesture is sideways or a scroll. */
export const LOCK_DISTANCE = 10

/** Which way a gesture is going, or null while it's too short to tell. */
export function lockAxis(dx: number, dy: number): 'x' | 'y' | null {
  const ax = Math.abs(dx)
  const ay = Math.abs(dy)
  if (Math.max(ax, ay) < LOCK_DISTANCE) return null
  // Clearly sideways only; anything near diagonal stays a scroll, so lyrics scroll as before.
  return ax > ay * 1.5 ? 'x' : 'y'
}

export interface SwipeEnd {
  dx: number // px, positive = finger moved right
  ms: number // how long the finger was down
  width: number // width of the swiped area
}

/**
 * The set step a finished sideways swipe asks for: +1 (next song, finger moved left), -1 (previous
 * song, finger moved right) or 0 (too short or slow: snap back). A long drag counts, and so does a
 * short quick flick.
 */
export function swipeStep({ dx, ms, width }: SwipeEnd): -1 | 0 | 1 {
  const dist = Math.abs(dx)
  const far = dist >= Math.min(90, width * 0.25)
  const flick = dist >= 40 && dist / Math.max(ms, 1) >= 0.5
  if (!far && !flick) return 0
  return dx < 0 ? 1 : -1
}

/** How far the song follows the finger: one to one, or a third of that past the first or last song. */
export function dragOffset(dx: number, canGo: (step: -1 | 1) => boolean): number {
  const step = dx < 0 ? 1 : -1
  return canGo(step) ? dx : dx / 3
}
