import { describe, expect, it } from 'vitest'
import { matchSong, mergeLibraries, tagsIn } from './search'

const song = { title: 'Silent Night', author: 'Franz Gruber', tags: ['Christmas', 'Carol'] }

describe('song search', () => {
  it('searches everything by default, like before', () => {
    expect(matchSong(song, 'night')).toBe(true)
    expect(matchSong(song, 'gruber')).toBe(true)
    expect(matchSong(song, 'carol')).toBe(true)
    expect(matchSong(song, 'easter')).toBe(false)
    expect(matchSong(song, '  ')).toBe(true)
  })

  it('searches one field when asked', () => {
    expect(matchSong(song, 'night', 'name')).toBe(true)
    expect(matchSong(song, 'gruber', 'name')).toBe(false)
    expect(matchSong(song, 'GRUBER', 'artist')).toBe(true)
    expect(matchSong(song, 'night', 'artist')).toBe(false)
    expect(matchSong(song, 'christ', 'tag')).toBe(true)
    expect(matchSong(song, 'silent', 'tag')).toBe(false)
    expect(matchSong({ title: 'X', author: '' }, 'x', 'tag')).toBe(false)
  })

  it('merges libraries by title and marks where each song is', () => {
    const merged = mergeLibraries([
      { libraryId: 'a', libraryName: 'Grace Church', songs: [{ title: 'Be Thou My Vision' }, { title: 'Amazing Grace' }] },
      { libraryId: 'b', libraryName: 'Youth', songs: [{ title: 'amazing grace' }, { title: 'Build My Life' }] },
    ])
    expect(merged.map((s) => [s.title, s.libraryId])).toEqual([
      ['Amazing Grace', 'a'],
      ['amazing grace', 'b'],
      ['Be Thou My Vision', 'a'],
      ['Build My Life', 'b'],
    ])
    expect(merged[1].libraryName).toBe('Youth')
  })

  it('lists each tag once', () => {
    expect(tagsIn([{ tags: ['Easter', 'christmas'] }, { tags: ['Christmas'] }, {}])).toEqual(['christmas', 'Easter'])
  })
})
