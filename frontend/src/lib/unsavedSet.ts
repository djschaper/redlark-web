import type { Person } from './types'

// The set being built but not saved yet, kept on this device so a refresh or a closed tab doesn't
// lose it. Only ever in this browser: it never becomes one of the library's saved sets.
export const LS_UNSAVED_SET = 'redlark.unsavedSet'

export interface UnsavedSet {
  user: string | null // who built it (null in the desktop app), so another sign-in doesn't see it
  library: string
  name: string
  date?: string // the set's date, YYYY-MM-DD (missing from a copy kept before sets had dates)
  naming?: boolean // the name box was open (a name of its own)
  entries: { songId: string; key: string }[]
  rosterTeamId: string | null
  roster: Person[]
}

type Storage = Pick<globalThis.Storage, 'getItem' | 'setItem' | 'removeItem'>

function storage(): Storage | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage
  } catch {
    return null
  }
}

export function readUnsavedSet(store: Storage | null = storage()): UnsavedSet | null {
  try {
    const d = JSON.parse(store?.getItem(LS_UNSAVED_SET) || 'null')
    return d && typeof d.library === 'string' && Array.isArray(d.entries) ? d : null
  } catch {
    return null
  }
}

export function writeUnsavedSet(d: UnsavedSet | null, store: Storage | null = storage()): void {
  try {
    if (d) store?.setItem(LS_UNSAVED_SET, JSON.stringify(d))
    else store?.removeItem(LS_UNSAVED_SET)
  } catch {
    /* private mode or full: the set just isn't kept */
  }
}

/** The kept set's songs that are still in the library, with their current titles, if it belongs
 * to this library and person. */
export function unsavedSetFor(
  d: UnsavedSet | null,
  library: string,
  user: string | null,
  songs: { id: string; title: string }[],
): { songId: string; title: string; key: string }[] | null {
  if (!d || d.library !== library || (d.user ?? null) !== user) return null
  const titles = new Map(songs.map((s) => [s.id, s.title]))
  const kept = d.entries
    .filter((e) => e && typeof e.songId === 'string' && titles.has(e.songId))
    .map((e) => ({ songId: e.songId, title: titles.get(e.songId)!, key: typeof e.key === 'string' ? e.key : '' }))
  return kept.length ? kept : null
}
