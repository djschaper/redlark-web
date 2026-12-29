import { describe, expect, it } from 'vitest'
import { closeWelcome, closedWelcomes, LS_WELCOME_CLOSED, onlySample, showWelcome, WELCOME_SONG_UUID } from './welcome'

function memory(start: Record<string, string> = {}) {
  const data = { ...start }
  return {
    data,
    getItem: (k: string) => data[k] ?? null,
    setItem: (k: string, v: string) => {
      data[k] = v
    },
  }
}

const sample = { uuid: WELCOME_SONG_UUID }
const other = { uuid: 'aaaaaaaa-0000-4000-8000-000000000000' }

describe('welcome', () => {
  it('shows only while the sample is the only song', () => {
    expect(onlySample([sample])).toBe(true)
    expect(onlySample([sample, other])).toBe(false)
    expect(onlySample([])).toBe(false)
    expect(showWelcome('lib1', [sample], [])).toBe(true)
    expect(showWelcome(null, [sample], [])).toBe(false)
  })

  it('stays closed once closed, per library', () => {
    const store = memory()
    closeWelcome('lib1', store)
    closeWelcome('lib1', store)
    expect(closedWelcomes(store)).toEqual(['lib1'])
    expect(showWelcome('lib1', [sample], closedWelcomes(store))).toBe(false)
    expect(showWelcome('lib2', [sample], closedWelcomes(store))).toBe(true)
  })

  it('ignores a damaged setting', () => {
    expect(closedWelcomes(memory({ [LS_WELCOME_CLOSED]: '{bad' }))).toEqual([])
    expect(closedWelcomes(memory({ [LS_WELCOME_CLOSED]: '[1,"lib3"]' }))).toEqual(['lib3'])
    expect(closedWelcomes(null)).toEqual([])
  })
})
