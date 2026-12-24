import { describe, expect, it } from 'vitest'
import { dragOffset, lockAxis, swipeStep } from './swipe'

describe('swipe', () => {
  it('waits until the finger has moved a little', () => {
    expect(lockAxis(4, 3)).toBeNull()
    expect(lockAxis(-9, 0)).toBeNull()
  })

  it('treats only clearly sideways movement as a swipe', () => {
    expect(lockAxis(30, 5)).toBe('x')
    expect(lockAxis(-30, 10)).toBe('x')
    expect(lockAxis(5, 30)).toBe('y')
    expect(lockAxis(20, 18)).toBe('y') // diagonal: leave it to scrolling
  })

  it('moves to the next song when the finger goes left, the previous when it goes right', () => {
    expect(swipeStep({ dx: -120, ms: 400, width: 390 })).toBe(1)
    expect(swipeStep({ dx: 120, ms: 400, width: 390 })).toBe(-1)
  })

  it('snaps back on a short, slow drag', () => {
    expect(swipeStep({ dx: -60, ms: 600, width: 390 })).toBe(0)
    expect(swipeStep({ dx: 30, ms: 40, width: 390 })).toBe(0)
  })

  it('counts a short quick flick', () => {
    expect(swipeStep({ dx: -50, ms: 80, width: 390 })).toBe(1)
  })

  it('needs a quarter of a narrow area, at most 90px on a wide one', () => {
    expect(swipeStep({ dx: -70, ms: 1000, width: 240 })).toBe(1)
    expect(swipeStep({ dx: -95, ms: 1000, width: 1200 })).toBe(1)
  })

  it('resists past the first or last song', () => {
    expect(dragOffset(-90, () => true)).toBe(-90)
    expect(dragOffset(-90, (s) => s === -1)).toBe(-30)
    expect(dragOffset(60, (s) => s === 1)).toBe(20)
  })
})
