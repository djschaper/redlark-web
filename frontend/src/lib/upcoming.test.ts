import { describe, expect, it } from 'vitest'
import type { SetSummary } from './types'
import { localToday, pickOfflineSets, setDate } from './upcoming'

const set = (name: string, last_modified = '2026-01-01T00:00:00'): SetSummary => ({ id: name, name, last_modified })
const names = (sets: SetSummary[]) => sets.map((s) => s.name)

describe('offline sets', () => {
  it('reads the date at the start of a set name', () => {
    expect(setDate('2026-12-27')).toBe('2026-12-27')
    expect(setDate(' 2026-12-24 Christmas Eve')).toBe('2026-12-24')
    expect(setDate('Christmas 2026-12-24')).toBeNull()
    expect(setDate('2026-02-30')).toBeNull()
    expect(setDate('Youth night')).toBeNull()
  })

  it("formats today's date on this device", () => {
    expect(localToday(new Date(2027, 0, 3, 23, 59))).toBe('2027-01-03')
  })

  it('keeps the next four sets and the last one before today', () => {
    const sets = [
      '2026-12-06', '2026-12-13', '2026-12-20', '2026-12-24 Christmas Eve', '2026-12-27',
      '2027-01-03', '2027-01-10', '2027-01-17', 'Youth night',
    ].map((n) => set(n))
    expect(names(pickOfflineSets(sets, '2026-12-24'))).toEqual([
      '2026-12-20', '2026-12-24 Christmas Eve', '2026-12-27', '2027-01-03', '2027-01-10',
    ])
  })

  it('keeps only past sets when nothing is planned yet', () => {
    expect(names(pickOfflineSets([set('2026-11-01'), set('2026-11-08')], '2026-12-24'))).toEqual(['2026-11-08'])
  })

  it('keeps the most recently changed sets when none are dated', () => {
    const sets = [set('A', '2026-12-01T10:00:00'), set('B', '2026-12-20T10:00:00'), set('C', '2026-12-10T10:00:00'), set('D', '2026-11-01T10:00:00')]
    expect(names(pickOfflineSets(sets, '2026-12-24'))).toEqual(['B', 'C', 'A'])
  })
})
