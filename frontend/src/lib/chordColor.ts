import { ref, watch } from 'vue'

/**
 * Chord colour in the song sheet, chosen in Settings and kept on this device: 'accent' shows chords
 * in the theme color (the default, Redlark blue unless Settings picks another theme), 'plain' in the
 * same colour as the lyrics, and 'custom' in a colour the user picks (customChord). It applies to the
 * song preview and, when printChords is 'screen', to what Redlark prints and exports (see
 * SongSheet.vue, lib/colors.ts and the export calls in api.ts).
 */
export type ChordColor = 'accent' | 'plain' | 'custom'

const LS_KEY = 'redlark.chordColor'
const LS_CUSTOM = 'redlark.chordCustom'
const LS_PRINT = 'redlark.printChords'

/** Chords in printouts, PDFs and exported pages: black (the default, for black-and-white printing) or as on screen. */
export type PrintChords = 'screen' | 'black'

/** The colour Custom starts with, before the user picks one. */
export const DEFAULT_CUSTOM_CHORD = '#c0392b'

function get(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null // no storage (private mode, tests)
  }
}

function set(key: string, value: string): void {
  try {
    localStorage.setItem(key, value)
  } catch {
    /* private mode */
  }
}

function stored(): ChordColor {
  const v = get(LS_KEY)
  return v === 'plain' || v === 'custom' ? v : 'accent'
}

function storedCustom(): string {
  const v = get(LS_CUSTOM)
  return v && /^#[0-9a-f]{6}$/i.test(v) ? v.toLowerCase() : DEFAULT_CUSTOM_CHORD
}

export const chordColor = ref<ChordColor>(stored())
export const customChord = ref<string>(storedCustom())
// Black unless the user picks Same as screen: most printing is black and white.
export const printChords = ref<PrintChords>(get(LS_PRINT) === 'screen' ? 'screen' : 'black')

watch(chordColor, (v) => set(LS_KEY, v))
watch(customChord, (v) => set(LS_CUSTOM, v))
watch(printChords, (v) => set(LS_PRINT, v))

/** Whether chords are drawn in a highlight colour (the theme's or the user's own). */
export function highlightChords(): boolean {
  return chordColor.value !== 'plain'
}

/** Whether printouts, PDFs and exported pages draw chords in a highlight colour. */
export function highlightChordsInExports(): boolean {
  return highlightChords() && printChords.value !== 'black'
}
