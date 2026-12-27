import { describe, expect, it } from 'vitest'
import { drawerProgress, EDGE_WIDTH, edgeSwipeOpens, startsAtEdge } from './edgeSwipe'

describe('edge swipe', () => {
  it('starts only near the left edge', () => {
    expect(startsAtEdge(0)).toBe(true)
    expect(startsAtEdge(EDGE_WIDTH)).toBe(true)
    expect(startsAtEdge(EDGE_WIDTH + 1)).toBe(false)
    expect(startsAtEdge(200)).toBe(false)
  })

  it('opens the list after a long enough drag to the right', () => {
    expect(edgeSwipeOpens({ dx: 120, ms: 600, drawerWidth: 300 })).toBe(true)
    expect(edgeSwipeOpens({ dx: 60, ms: 600, drawerWidth: 300 })).toBe(false)
  })

  it('opens the list after a quick short flick', () => {
    expect(edgeSwipeOpens({ dx: 50, ms: 80, drawerWidth: 300 })).toBe(true)
    expect(edgeSwipeOpens({ dx: 20, ms: 20, drawerWidth: 300 })).toBe(false)
  })

  it('never opens when the finger goes back left', () => {
    expect(edgeSwipeOpens({ dx: -150, ms: 100, drawerWidth: 300 })).toBe(false)
  })

  it('follows the finger, from closed to fully open', () => {
    expect(drawerProgress(-20, 300)).toBe(0)
    expect(drawerProgress(150, 300)).toBe(0.5)
    expect(drawerProgress(500, 300)).toBe(1)
  })
})
