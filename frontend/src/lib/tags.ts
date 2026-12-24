import type { TagCount } from './types'

export const MAX_TAG_LENGTH = 40

/** Same rules as the server: no semicolons (the OpenSong separator), single spaces, 40 characters. */
export function normalizeTag(tag: string): string {
  return tag.replace(/;/g, ' ').replace(/\s+/g, ' ').trim().slice(0, MAX_TAG_LENGTH).trim()
}

/** Adds a tag, reusing the library's spelling of it and skipping one the song already has. */
export function addTag(current: string[], raw: string, known: TagCount[]): string[] {
  const tag = normalizeTag(raw)
  if (!tag) return current
  const key = tag.toLocaleLowerCase()
  if (current.some((t) => t.toLocaleLowerCase() === key)) return current
  const existing = known.find((k) => k.name.toLocaleLowerCase() === key)
  return [...current, existing ? existing.name : tag]
}

/** Existing tags to suggest for what's typed: ones that start with it first, then ones that contain it. */
export function suggestTags(query: string, known: TagCount[], chosen: string[], limit = 8): TagCount[] {
  const q = normalizeTag(query).toLocaleLowerCase()
  const taken = new Set(chosen.map((t) => t.toLocaleLowerCase()))
  const open = known.filter((k) => !taken.has(k.name.toLocaleLowerCase()))
  if (!q) return open.slice(0, limit)
  const starts = open.filter((k) => k.name.toLocaleLowerCase().startsWith(q))
  const contains = open.filter((k) => !k.name.toLocaleLowerCase().startsWith(q) && k.name.toLocaleLowerCase().includes(q))
  return [...starts, ...contains].slice(0, limit)
}

/** Whether a song matches the song list search: title, author or one of its tags. */
export function songMatches(song: { title: string; author: string; tags?: string[] }, query: string): boolean {
  const q = query.trim().toLocaleLowerCase()
  if (!q) return true
  return (
    song.title.toLocaleLowerCase().includes(q) ||
    song.author.toLocaleLowerCase().includes(q) ||
    (song.tags ?? []).some((t) => t.toLocaleLowerCase().includes(q))
  )
}
