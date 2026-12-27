import { ref, watch } from 'vue'
import { transposeChord } from './chords'

/**
 * Capo in the song preview. A song's chords are written as they sound (in its key); with a capo on
 * fret N the guitarist plays the shapes N semitones lower. The preview shows those capo chords, or
 * both the capo chords and the chords as they sound ('both'), chosen in Settings or the capo menu
 * and kept on this device. Exports and printouts keep the chords as they sound.
 */
export type CapoChords = 'capo' | 'both'

/** Capo positions the capo menu offers (0 is no capo). */
export const CAPO_POSITIONS = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]

const LS_KEY = 'redlark.capoChords'

function get(): string | null {
  try {
    return localStorage.getItem(LS_KEY)
  } catch {
    return null // no storage (private mode, tests)
  }
}

/** Capo chords only (the default), or capo chords with the chords as they sound. */
export const capoChords = ref<CapoChords>(get() === 'both' ? 'both' : 'capo')

watch(capoChords, (v) => {
  try {
    localStorage.setItem(LS_KEY, v)
  } catch {
    /* private mode */
  }
})

/** The capo fret in a song's Capo field ("2", "Capo 3", "3rd fret"), or 0 when it has none. */
export function parseCapo(text: string | null | undefined): number {
  const m = /\d+/.exec(text || '')
  if (!m) return 0
  const n = parseInt(m[0], 10)
  return n > 0 && n < 12 ? n : 0
}

/** The chord shape to play with a capo on fret `capo`, for a chord as it sounds. */
export function capoChord(chord: string, capo: number): string {
  return capo ? transposeChord(chord, -capo) : chord
}
