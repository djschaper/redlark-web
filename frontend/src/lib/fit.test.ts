import { describe, expect, it } from 'vitest'
import { minColumnHeight, packColumns, planFit } from './fit'

describe('fit layout', () => {
  it('packs sections into columns in order', () => {
    expect(packColumns([3, 3, 3, 3], 6)).toEqual([[0, 1], [2, 3]])
    expect(packColumns([5, 1, 1, 5], 6)).toEqual([[0, 1], [2, 3]])
    expect(packColumns([7], 6)).toEqual([[0]]) // a section taller than the cap still gets a column
  })

  it('finds the shortest tallest column for a column count', () => {
    expect(minColumnHeight([3, 3, 3, 3], 1)).toBe(12)
    expect(minColumnHeight([3, 3, 3, 3], 2)).toBe(6)
    expect(minColumnHeight([3, 3, 3, 3], 3)).toBe(6)
    expect(minColumnHeight([1, 2, 3, 4, 5], 2)).toBe(9)
    expect(minColumnHeight([], 2)).toBe(0)
  })

  it('uses one column when the song is short', () => {
    const plan = planFit({
      blocks: [{ width: 300, height: 100 }, { width: 300, height: 100 }],
      header: 50,
      footer: 0,
      gap: 30,
      width: 600,
      height: 1000,
    })
    expect(plan.groups).toEqual([[0, 1]])
    expect(plan.scale).toBeCloseTo(2) // width-bound: 600 / 300
  })

  it('spreads a long song across columns on a wide screen', () => {
    const blocks = Array.from({ length: 6 }, () => ({ width: 300, height: 200 }))
    const plan = planFit({ blocks, header: 60, footer: 20, gap: 30, width: 1300, height: 700 })
    expect(plan.groups.length).toBe(3)
    // 3 columns of 400 tall fit the height (700 / 480), so the width limits it: 1300 / 960.
    expect(plan.scale).toBeCloseTo(1300 / 960)
  })

  it('shrinks the text to fit everything on a phone', () => {
    const blocks = Array.from({ length: 6 }, () => ({ width: 300, height: 200 }))
    const plan = planFit({ blocks, header: 60, footer: 20, gap: 30, width: 360, height: 640 })
    // One column: min(360/300, 640/1280) = 0.5. Two: min(360/630, 640/680) = 0.571.
    expect(plan.groups.length).toBe(2)
    expect(plan.scale).toBeCloseTo(360 / 630)
  })

  it('keeps the scale within limits', () => {
    const tiny = planFit({ blocks: [{ width: 10, height: 10 }], header: 0, footer: 0, gap: 0, width: 1000, height: 1000 })
    expect(tiny.scale).toBe(3)
    const huge = planFit({
      blocks: [{ width: 5000, height: 5000 }],
      header: 0,
      footer: 0,
      gap: 0,
      width: 100,
      height: 100,
      minScale: 0.3,
    })
    expect(huge.scale).toBe(0.3)
  })
})
