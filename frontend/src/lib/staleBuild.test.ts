import { describe, expect, it } from 'vitest'
import { RELOAD_GUARD_MS, RELOAD_KEY, isStaleBuildError, shouldReload } from './staleBuild'

function memoryStorage(initial: Record<string, string> = {}) {
  const items = new Map(Object.entries(initial))
  return {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => void items.set(key, value),
    items,
  }
}

describe('staleBuild', () => {
  it("recognizes an old build's missing script or style file in each browser", () => {
    expect(isStaleBuildError(new Error('Unable to preload CSS for https://redlark.ca/assets/LoginView-D1pKq9Sn.css'))).toBe(true)
    expect(isStaleBuildError(new TypeError('Failed to fetch dynamically imported module: https://redlark.ca/assets/LoginView-abc.js'))).toBe(true)
    expect(isStaleBuildError(new TypeError('error loading dynamically imported module: https://redlark.ca/assets/x.js'))).toBe(true)
    expect(isStaleBuildError(new TypeError('Importing a module script failed.'))).toBe(true)
  })

  it('leaves other errors alone', () => {
    expect(isStaleBuildError(new TypeError("Cannot read properties of undefined (reading 'title')"))).toBe(false)
    expect(isStaleBuildError(undefined)).toBe(false)
    expect(isStaleBuildError({ message: 'Unable to preload CSS' })).toBe(false)
  })

  it('reloads the first time and notes when', () => {
    const storage = memoryStorage()
    expect(shouldReload({ now: 1_000_000, online: true, storage })).toBe(true)
    expect(storage.items.get(RELOAD_KEY)).toBe('1000000')
  })

  it("doesn't reload again if the reload just before failed the same way", () => {
    const storage = memoryStorage({ [RELOAD_KEY]: '1000000' })
    expect(shouldReload({ now: 1_000_000 + 2_000, online: true, storage })).toBe(false)
    expect(shouldReload({ now: 1_000_000 + RELOAD_GUARD_MS, online: true, storage })).toBe(true)
  })

  it("doesn't reload while offline", () => {
    const storage = memoryStorage()
    expect(shouldReload({ now: 1_000_000, online: false, storage })).toBe(false)
    expect(storage.items.size).toBe(0)
  })

  it('still reloads once when storage is off or broken', () => {
    expect(shouldReload({ now: 1_000_000, online: true, storage: null })).toBe(true)
    const broken = {
      getItem: () => {
        throw new Error('SecurityError')
      },
      setItem: () => {
        throw new Error('SecurityError')
      },
    }
    expect(shouldReload({ now: 1_000_000, online: true, storage: broken })).toBe(true)
  })
})
