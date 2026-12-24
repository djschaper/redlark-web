import { describe, expect, it } from 'vitest'
import { chordColor, highlightChords } from './chordColor'

describe('chord color', () => {
  it('highlights chords in the theme blue unless set to plain', () => {
    expect(chordColor.value).toBe('accent')
    expect(highlightChords()).toBe(true)
    chordColor.value = 'plain'
    expect(highlightChords()).toBe(false)
    chordColor.value = 'accent'
    expect(highlightChords()).toBe(true)
  })
})
