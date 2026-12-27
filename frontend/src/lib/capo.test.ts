import { describe, expect, it } from 'vitest'
import { capoChord, parseCapo } from './capo'

describe('parseCapo', () => {
  it('reads the fret from the Capo field', () => {
    expect(parseCapo('2')).toBe(2)
    expect(parseCapo('Capo 3')).toBe(3)
    expect(parseCapo('5th fret')).toBe(5)
  })
  it('is 0 for no capo or a value out of range', () => {
    expect(parseCapo('')).toBe(0)
    expect(parseCapo(undefined)).toBe(0)
    expect(parseCapo('none')).toBe(0)
    expect(parseCapo('0')).toBe(0)
    expect(parseCapo('14')).toBe(0)
  })
})

describe('capoChord', () => {
  it('gives the shape to play with the capo on', () => {
    expect(capoChord('A', 2)).toBe('G')
    expect(capoChord('Bm7', 2)).toBe('Am7')
    expect(capoChord('D/F#', 2)).toBe('C/E')
    expect(capoChord('C', 1)).toBe('B')
  })
  it('leaves the chord as it is with no capo', () => {
    expect(capoChord('F#m', 0)).toBe('F#m')
  })
})
