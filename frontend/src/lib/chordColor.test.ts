import { describe, expect, it } from 'vitest'
import { chordColor, customChord, DEFAULT_CUSTOM_CHORD, highlightChords } from './chordColor'

describe('chord color', () => {
  it('highlights chords in the theme color unless set to plain', () => {
    expect(chordColor.value).toBe('accent')
    expect(highlightChords()).toBe(true)
    chordColor.value = 'plain'
    expect(highlightChords()).toBe(false)
    chordColor.value = 'custom'
    expect(highlightChords()).toBe(true)
    chordColor.value = 'accent'
    expect(highlightChords()).toBe(true)
  })

  it('starts Custom from a default colour', () => {
    expect(customChord.value).toBe(DEFAULT_CUSTOM_CHORD)
  })
})
