import { describe, expect, it } from 'vitest'
import { addTag, normalizeTag, songMatches, suggestTags } from './tags'

const known = [
  { name: 'Christmas', count: 12 },
  { name: 'Communion', count: 5 },
  { name: 'Easter', count: 4 },
  { name: 'Advent christmas', count: 1 },
]

describe('tags', () => {
  it('normalizes like the server', () => {
    expect(normalizeTag('  Joy ;  to   all ')).toBe('Joy to all')
    expect(normalizeTag('x'.repeat(60))).toHaveLength(40)
  })

  it('reuses the library spelling and skips duplicates', () => {
    expect(addTag([], 'christmas', known)).toEqual(['Christmas'])
    expect(addTag(['Christmas'], 'CHRISTMAS', known)).toEqual(['Christmas'])
    expect(addTag(['Christmas'], 'Palm Sunday', known)).toEqual(['Christmas', 'Palm Sunday'])
    expect(addTag(['Christmas'], '  ', known)).toEqual(['Christmas'])
  })

  it('suggests most used first, prefix matches before others, leaving out chosen tags', () => {
    expect(suggestTags('', known, ['Communion']).map((t) => t.name)).toEqual(['Christmas', 'Easter', 'Advent christmas'])
    expect(suggestTags('chr', known, []).map((t) => t.name)).toEqual(['Christmas', 'Advent christmas'])
    expect(suggestTags('co', known, ['Communion'])).toEqual([])
  })

  it('searches songs by title, author or tag', () => {
    const song = { title: 'Silent Night', author: 'Gruber', tags: ['Christmas', 'Carol'] }
    expect(songMatches(song, 'carol')).toBe(true)
    expect(songMatches(song, 'gruber')).toBe(true)
    expect(songMatches(song, 'easter')).toBe(false)
    expect(songMatches({ title: 'X', author: '' }, 'x')).toBe(true)
  })
})
