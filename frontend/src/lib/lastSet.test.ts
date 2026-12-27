import { describe, expect, it } from 'vitest'
import { LS_LAST_SET, lastSetFor, lastSetGone, libraryForLastSet, readLastSet, writeLastSet, type LastSet } from './lastSet'

function memoryStore() {
  const m = new Map<string, string>()
  return {
    getItem: (k: string) => m.get(k) ?? null,
    setItem: (k: string, v: string) => void m.set(k, v),
    removeItem: (k: string) => void m.delete(k),
    m,
  }
}

const kept: LastSet = { user: 'u1', setsLibrary: 'lib1', setId: 's1', library: 'lib1', shared: false }

describe('last set', () => {
  it('is kept and read back, and removed', () => {
    const store = memoryStore()
    writeLastSet(kept, store)
    expect(readLastSet(store)).toEqual(kept)
    writeLastSet(null, store)
    expect(store.m.has(LS_LAST_SET)).toBe(false)
    expect(readLastSet(store)).toBeNull()
  })

  it('ignores a broken or partial copy', () => {
    const store = memoryStore()
    store.setItem(LS_LAST_SET, '{not json')
    expect(readLastSet(store)).toBeNull()
    store.setItem(LS_LAST_SET, JSON.stringify({ setsLibrary: 'lib1' }))
    expect(readLastSet(store)).toBeNull()
    store.setItem(LS_LAST_SET, JSON.stringify({ setsLibrary: 'lib1', setId: 's1' }))
    expect(readLastSet(store)).toEqual({ user: null, setsLibrary: 'lib1', setId: 's1', library: '', shared: false })
  })

  it('belongs to the person who opened it', () => {
    expect(lastSetFor(kept, 'u1')).toEqual(kept)
    expect(lastSetFor(kept, 'u2')).toBeNull()
    expect(lastSetFor(kept, null)).toBeNull()
    expect(lastSetFor({ ...kept, user: null }, null)).not.toBeNull() // desktop app
  })

  it('opens its library first only if the person still has it', () => {
    const libs = [{ id: 'lib1' }, { id: 'lib2' }]
    expect(libraryForLastSet({ ...kept, library: 'lib2' }, 'u1', libs)).toBe('lib2')
    expect(libraryForLastSet({ ...kept, library: 'gone' }, 'u1', libs)).toBe('')
    expect(libraryForLastSet(kept, 'u2', libs)).toBe('')
    expect(libraryForLastSet(null, 'u1', libs)).toBe('')
  })

  it('is dropped only when the set is gone for good', () => {
    expect(lastSetGone(404)).toBe(true)
    expect(lastSetGone(403)).toBe(true)
    expect(lastSetGone(0)).toBe(false) // offline
    expect(lastSetGone(503)).toBe(false) // offline, not saved on this device
    expect(lastSetGone(500)).toBe(false)
  })
})
