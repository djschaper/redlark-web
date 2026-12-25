import { describe, expect, it } from 'vitest'
import { dateBesideName, formatSetDate, nameForDate, savedName } from './setName'

describe('set names', () => {
  it('names a new set after its date', () => {
    expect(nameForDate('', '', '2026-12-27')).toBe('2026-12-27')
  })

  it('follows a new date while the name is still the date', () => {
    expect(nameForDate('2026-12-27', '2026-12-27', '2027-01-03')).toBe('2027-01-03')
  })

  it('keeps a suffix when the date changes', () => {
    expect(nameForDate('2026-12-24 Late', '2026-12-24', '2026-12-31')).toBe('2026-12-31 Late')
  })

  it("leaves a name of the person's own alone", () => {
    expect(nameForDate('Christmas Eve', '2026-12-24', '2026-12-23')).toBe('Christmas Eve')
    expect(nameForDate('Easter ideas', '', '2027-03-28')).toBe('Easter ideas')
  })

  it('saves under the date when the name is left empty', () => {
    expect(savedName('  ', '2026-12-27')).toBe('2026-12-27')
    expect(savedName(' Youth night ', '2026-12-27')).toBe('Youth night')
  })

  it('shows the date beside names that do not start with it', () => {
    expect(dateBesideName('2026-12-24 Late', '2026-12-24')).toBe(false)
    expect(dateBesideName('Christmas Eve', '2026-12-24')).toBe(true)
    expect(dateBesideName('Easter ideas', '')).toBe(false)
  })

  it('formats the date without shifting the day', () => {
    expect(formatSetDate('2026-12-24', 'en-US')).toBe('Dec 24, 2026')
    expect(formatSetDate('', 'en-US')).toBe('')
  })
})
