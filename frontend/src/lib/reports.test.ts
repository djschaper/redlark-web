import { describe, expect, it } from 'vitest'
import { formatDate, isoDate, lastSixMonths } from './reports'

describe('CCLI report dates', () => {
  it('defaults to the six months up to today', () => {
    expect(lastSixMonths(new Date(2026, 11, 24))).toEqual({ start: '2026-06-25', end: '2026-12-24' })
    expect(lastSixMonths(new Date(2026, 2, 1))).toEqual({ start: '2025-09-02', end: '2026-03-01' })
  })

  it('formats dates in local time', () => {
    expect(isoDate(new Date(2026, 0, 5))).toBe('2026-01-05')
    expect(formatDate('2026-07-05')).toBe('Jul 5, 2026')
  })
})
