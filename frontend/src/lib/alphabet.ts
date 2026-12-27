// The A to Z bar down the side of the song list: tap or slide along it to jump to the songs that start
// with a letter. These are the decisions, kept free of the DOM so they can be tested; AlphabetBar.vue
// feeds them the finger's position and SongList.vue scrolls to the row.

/** The bar's letters, top to bottom. "#" is for titles that start with a digit or a symbol. */
export const LETTERS = ['#', ...'ABCDEFGHIJKLMNOPQRSTUVWXYZ'] as const
export type Letter = (typeof LETTERS)[number]

/**
 * The letter a title files under: its first character, with any accent taken off ("Élan" is E).
 * Anything else, such as a digit, a quote mark or a letter outside A to Z, files under "#".
 */
export function letterOf(title: string): Letter {
  const first = title.trimStart().charAt(0).normalize('NFD').charAt(0).toUpperCase()
  return first >= 'A' && first <= 'Z' ? (first as Letter) : '#'
}

/**
 * The row to jump to for a letter: the first song filed under it. A letter with no songs goes to
 * the first song after it in the alphabet, or the last song when nothing comes after it. -1 for an
 * empty list.
 */
export function jumpIndex(letters: readonly Letter[], letter: Letter): number {
  if (!letters.length) return -1
  const exact = letters.indexOf(letter)
  if (exact >= 0) return exact
  const want = LETTERS.indexOf(letter)
  const after = letters.findIndex((l) => LETTERS.indexOf(l) > want)
  return after >= 0 ? after : letters.length - 1
}

/** The letter at a point on the bar, from 0 (the top) to 1 (the bottom); points past either end count as the end. */
export function letterAt(fraction: number): Letter {
  const i = Math.floor(Math.min(Math.max(fraction, 0), 0.9999) * LETTERS.length)
  return LETTERS[i]
}

/** The smallest height (px) a letter gets before the bar starts leaving some out. */
export const MIN_LETTER_HEIGHT = 13

/**
 * What the bar shows in this much height: every letter when they fit, otherwise every other one
 * (or fewer) with a dot standing in for the letters between. Sliding over a dot still picks the
 * letter under the finger, so no letter is out of reach.
 */
export function barLabels(height: number): string[] {
  if (height <= 0 || height >= LETTERS.length * MIN_LETTER_HEIGHT) return [...LETTERS]
  // Leave out more letters until what's left fits, one slot for each letter and each dot.
  const slots = Math.max(3, Math.floor(height / MIN_LETTER_HEIGHT))
  let out: string[] = []
  for (let step = 2; step <= LETTERS.length; step++) {
    out = []
    for (let i = 0; i < LETTERS.length; i += step) {
      if (out.length) out.push('•')
      out.push(LETTERS[i])
    }
    // Always end on Z, so the bottom of the bar reads as the end of the alphabet.
    if (out[out.length - 1] !== 'Z') out.push('•', 'Z')
    if (out.length <= slots) break
  }
  return out
}
