import { songMatches } from './tags'

/** What the song search looks in: everything (the default), or just the name, artist or tags. */
export type SearchField = 'all' | 'name' | 'artist' | 'tag'

export const SEARCH_FIELDS: { value: SearchField; label: string }[] = [
  { value: 'all', label: 'Everything' },
  { value: 'name', label: 'Name' },
  { value: 'artist', label: 'Artist' },
  { value: 'tag', label: 'Tag' },
]

/** Where the song search looks: the library open now (the default), every library, or one by id. */
export const ALL_LIBRARIES = '*'

type Searchable = { title: string; author: string; tags?: string[] }

/** Whether a song matches the search in the given field. "all" is the song list's usual search. */
export function matchSong(song: Searchable, query: string, field: SearchField = 'all'): boolean {
  const q = query.trim().toLocaleLowerCase()
  if (!q) return true
  switch (field) {
    case 'name':
      return song.title.toLocaleLowerCase().includes(q)
    case 'artist':
      return song.author.toLocaleLowerCase().includes(q)
    case 'tag':
      return (song.tags ?? []).some((t) => t.toLocaleLowerCase().includes(q))
    default:
      return songMatches(song, q)
  }
}

/** Songs from several libraries in one list, by title, each marked with the library it's in. */
export function mergeLibraries<S extends { title: string }>(
  byLibrary: { libraryId: string; libraryName: string; songs: S[] }[],
): (S & { libraryId: string; libraryName: string })[] {
  const all = byLibrary.flatMap((l) => l.songs.map((s) => ({ ...s, libraryId: l.libraryId, libraryName: l.libraryName })))
  return all.sort(
    (a, b) =>
      a.title.localeCompare(b.title, undefined, { sensitivity: 'base' }) ||
      a.libraryName.localeCompare(b.libraryName, undefined, { sensitivity: 'base' }),
  )
}

/** Every tag used by these songs, once each, in alphabetical order. */
export function tagsIn(songs: { tags?: string[] }[]): string[] {
  const seen = new Map<string, string>()
  for (const s of songs) for (const t of s.tags ?? []) if (!seen.has(t.toLocaleLowerCase())) seen.set(t.toLocaleLowerCase(), t)
  return [...seen.values()].sort((a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' }))
}
