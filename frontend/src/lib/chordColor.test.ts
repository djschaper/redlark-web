import { describe, expect, it } from 'vitest'
import {
  chordColor,
  customChord,
  DEFAULT_CUSTOM_CHORD,
  highlightChords,
  highlightChordsInExports,
  printChords,
} from './chordColor'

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

  it('prints and exports black chords by default while the screen stays colored', () => {
    expect(printChords.value).toBe('black')
    expect(highlightChords()).toBe(true)
    expect(highlightChordsInExports()).toBe(false)
    printChords.value = 'screen'
    expect(highlightChordsInExports()).toBe(true)
    chordColor.value = 'plain'
    expect(highlightChordsInExports()).toBe(false)
    chordColor.value = 'accent'
    printChords.value = 'black'
  })
})
