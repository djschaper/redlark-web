import { ref, watch } from 'vue'

/**
 * Chord colour in the song sheet, chosen in Settings and kept on this device: 'accent' shows chords
 * in the theme blue (the default), 'plain' in the same colour as the lyrics. It applies to the song
 * preview and to what Redlark prints and exports (see SongSheet.vue and the export calls in api.ts).
 */
export type ChordColor = 'accent' | 'plain'

const LS_KEY = 'redlark.chordColor'

function stored(): ChordColor {
  try {
    return localStorage.getItem(LS_KEY) === 'plain' ? 'plain' : 'accent'
  } catch {
    return 'accent' // no storage (private mode, tests)
  }
}

export const chordColor = ref<ChordColor>(stored())

watch(chordColor, (v) => {
  try {
    localStorage.setItem(LS_KEY, v)
  } catch {
    /* private mode */
  }
})

/** Whether chords are drawn in the highlight colour. */
export function highlightChords(): boolean {
  return chordColor.value !== 'plain'
}
