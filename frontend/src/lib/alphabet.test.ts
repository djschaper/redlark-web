import { describe, expect, it } from 'vitest'
import { barLabels, jumpIndex, letterAt, letterOf, LETTERS, MIN_LETTER_HEIGHT, type Letter } from './alphabet'

describe('letterOf', () => {
  it('files a title under its first letter', () => {
    expect(letterOf('Amazing Grace')).toBe('A')
    expect(letterOf('be Thou My Vision')).toBe('B')
    expect(letterOf('  Holy, Holy, Holy')).toBe('H')
  })
  it('takes accents off', () => {
    expect(letterOf('Élan')).toBe('E')
    expect(letterOf('Ñ')).toBe('N')
  })
  it('files digits, symbols and other letters under #', () => {
    expect(letterOf('10,000 Reasons')).toBe('#')
    expect(letterOf("'Tis So Sweet")).toBe('#')
    expect(letterOf('주님의 사랑')).toBe('#')
    expect(letterOf('')).toBe('#')
  })
})

describe('jumpIndex', () => {
  const rows: Letter[] = ['#', 'A', 'A', 'B', 'H', 'H', 'T']
  it('goes to the first song under the letter', () => {
    expect(jumpIndex(rows, '#')).toBe(0)
    expect(jumpIndex(rows, 'A')).toBe(1)
    expect(jumpIndex(rows, 'H')).toBe(4)
  })
  it('goes to the next letter that has songs', () => {
    expect(jumpIndex(rows, 'C')).toBe(4)
    expect(jumpIndex(rows, 'S')).toBe(6)
  })
  it('goes to the last song past the end', () => {
    expect(jumpIndex(rows, 'Z')).toBe(6)
  })
  it('skips a # song that sorted after the letters', () => {
    expect(jumpIndex(['A', 'C', '#'], 'B')).toBe(1)
  })
  it('has nowhere to go in an empty list', () => {
    expect(jumpIndex([], 'A')).toBe(-1)
  })
})

describe('letterAt', () => {
  it('splits the bar evenly', () => {
    expect(letterAt(0)).toBe('#')
    expect(letterAt(1 / 27 + 0.001)).toBe('A')
    expect(letterAt(0.999)).toBe('Z')
  })
  it('counts points past the ends as the ends', () => {
    expect(letterAt(-0.5)).toBe('#')
    expect(letterAt(1.5)).toBe('Z')
  })
})

describe('barLabels', () => {
  it('shows every letter when there is room', () => {
    expect(barLabels(LETTERS.length * MIN_LETTER_HEIGHT)).toEqual([...LETTERS])
  })
  it('leaves letters out with dots when short, and still fits', () => {
    for (const h of [300, 200, 120, 60]) {
      const labels = barLabels(h)
      expect(labels.length).toBeLessThanOrEqual(Math.max(3, Math.floor(h / MIN_LETTER_HEIGHT)))
      expect(labels[0]).toBe('#')
      expect(labels[labels.length - 1]).toBe('Z')
      expect(labels).toContain('•')
    }
  })
})
