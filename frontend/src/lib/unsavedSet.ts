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
  // libraryId: the song's library, when it's another one (picked with "All libraries")
  entries: { songId: string; key: string; libraryId?: string }[]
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

/** The kept set's songs that are still in their libraries, with their current titles, if it belongs
 * to this library and person. ``others`` has the song lists of the other libraries it uses (songs
 * picked with "All libraries"); those entries come back with their libraryId. */
export function unsavedSetFor(
  d: UnsavedSet | null,
  library: string,
  user: string | null,
  songs: { id: string; title: string }[],
  others: Record<string, { id: string; title: string }[]> = {},
): { songId: string; title: string; key: string; libraryId?: string }[] | null {
  if (!d || d.library !== library || (d.user ?? null) !== user) return null
  const titles = new Map<string, Map<string, string>>([[library, new Map(songs.map((s) => [s.id, s.title]))]])
  for (const [lib, list] of Object.entries(others)) {
    if (lib !== library) titles.set(lib, new Map(list.map((s) => [s.id, s.title])))
  }
  const kept: { songId: string; title: string; key: string; libraryId?: string }[] = []
  for (const e of d.entries) {
    if (!e || typeof e.songId !== 'string') continue
    const lib = typeof e.libraryId === 'string' && e.libraryId ? e.libraryId : library
    const title = titles.get(lib)?.get(e.songId)
    if (title === undefined) continue
    const key = typeof e.key === 'string' ? e.key : ''
    kept.push(lib === library ? { songId: e.songId, title, key } : { songId: e.songId, title, key, libraryId: lib })
  }
  return kept.length ? kept : null
}

/** The other libraries an unsaved set has songs from. */
export function otherLibrariesIn(d: UnsavedSet | null): string[] {
  if (!d) return []
  const libs = d.entries.map((e) => e?.libraryId).filter((l): l is string => typeof l === 'string' && !!l && l !== d.library)
  return [...new Set(libs)]
}
