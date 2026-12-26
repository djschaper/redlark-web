import { describe, expect, it } from 'vitest'
import {
  LS_UNSAVED_SET,
  otherLibrariesIn,
  readUnsavedSet,
  unsavedSetFor,
  writeUnsavedSet,
  type UnsavedSet,
} from './unsavedSet'

function memoryStore() {
  const m = new Map<string, string>()
  return {
    getItem: (k: string) => m.get(k) ?? null,
    setItem: (k: string, v: string) => void m.set(k, v),
    removeItem: (k: string) => void m.delete(k),
    m,
  }
}

const songs = [
  { id: 'a', title: 'Amazing Grace' },
  { id: 'b', title: 'Be Thou My Vision' },
]

const draft: UnsavedSet = {
  user: 'u1',
  library: 'lib1',
  name: '',
  date: '2026-12-27',
  naming: false,
  entries: [
    { songId: 'b', key: 'D' },
    { songId: 'gone', key: 'C' },
    { songId: 'a', key: '' },
  ],
  rosterTeamId: null,
  roster: [],
}

describe('unsaved set', () => {
  it('keeps the set on the device and removes it again', () => {
    const store = memoryStore()
    writeUnsavedSet(draft, store)
    expect(readUnsavedSet(store)).toEqual(draft)
    writeUnsavedSet(null, store)
    expect(store.m.has(LS_UNSAVED_SET)).toBe(false)
    expect(readUnsavedSet(store)).toBeNull()
  })

  it('ignores a damaged copy', () => {
    const store = memoryStore()
    store.setItem(LS_UNSAVED_SET, '{not json')
    expect(readUnsavedSet(store)).toBeNull()
    store.setItem(LS_UNSAVED_SET, JSON.stringify({ name: 'x' }))
    expect(readUnsavedSet(store)).toBeNull()
  })

  it('brings back the songs still in the library, in order, with current titles', () => {
    expect(unsavedSetFor(draft, 'lib1', 'u1', songs)).toEqual([
      { songId: 'b', title: 'Be Thou My Vision', key: 'D' },
      { songId: 'a', title: 'Amazing Grace', key: '' },
    ])
  })

  it('only for the same library and person', () => {
    expect(unsavedSetFor(draft, 'lib2', 'u1', songs)).toBeNull()
    expect(unsavedSetFor(draft, 'lib1', 'u2', songs)).toBeNull()
    expect(unsavedSetFor(draft, 'lib1', null, songs)).toBeNull()
    expect(unsavedSetFor({ ...draft, user: null }, 'lib1', null, songs)).toHaveLength(2)
  })

  it('has nothing to bring back when none of its songs are left', () => {
    expect(unsavedSetFor(draft, 'lib1', 'u1', [{ id: 'z', title: 'Other' }])).toBeNull()
  })

  it('brings back songs from other libraries too, when their lists are given', () => {
    const mixed: UnsavedSet = {
      ...draft,
      entries: [
        { songId: 'a', key: 'G' },
        { songId: 'x', key: 'D', libraryId: 'archive' },
        { songId: 'y', key: 'E', libraryId: 'archive' },
        { songId: 'b', key: '', libraryId: 'lib1' },
      ],
    }
    expect(otherLibrariesIn(mixed)).toEqual(['archive'])
    expect(unsavedSetFor(mixed, 'lib1', 'u1', songs, { archive: [{ id: 'x', title: 'Old Hymn' }] })).toEqual([
      { songId: 'a', title: 'Amazing Grace', key: 'G' },
      { songId: 'x', title: 'Old Hymn', key: 'D', libraryId: 'archive' },
      { songId: 'b', title: 'Be Thou My Vision', key: '' },
    ])
    // Without the other library's list, its songs are left out.
    expect(unsavedSetFor(mixed, 'lib1', 'u1', songs)).toHaveLength(2)
  })
})
