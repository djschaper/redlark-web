import { describe, expect, it } from 'vitest'
import {
  isModifierOnly,
  keyLabel,
  keyName,
  keysFor,
  nextPageTop,
  PAGE_PAD,
  pageTurn,
  prevPageTop,
  turnDirection,
  type Row,
} from './pageTurner'

const none = { next: '', prev: '' }

// A song of `count` lines, 30px each, starting at `start`, with a section title before every 8th.
function song(count: number, start = 0): Row[] {
  const rows: Row[] = []
  let y = start
  for (let i = 0; i < count; i++) {
    if (i % 8 === 0) {
      rows.push({ top: y, bottom: y + 20, heading: true })
      y += 20
    }
    rows.push({ top: y, bottom: y + 30 })
    y += 30
  }
  return rows
}

describe('page turner keys', () => {
  it('names keys with their modifiers', () => {
    expect(keyName({ key: 'PageDown' })).toBe('PageDown')
    expect(keyName({ key: ' ' })).toBe('Space')
    expect(keyName({ key: ' ', shiftKey: true })).toBe('Shift+Space')
    expect(keyName({ key: 'ArrowRight', ctrlKey: true })).toBe('Ctrl+ArrowRight')
    expect(keyName({ key: 'n' })).toBe('N')
  })

  it('still names a key the browser can not', () => {
    expect(keyName({ key: 'Unidentified', code: 'F13' })).toBe('F13')
    expect(keyName({ key: 'Unidentified', code: 'Unidentified', keyCode: 183 })).toBe('Key183')
  })

  it('labels keys for people', () => {
    expect(keyLabel('PageDown')).toBe('Page Down')
    expect(keyLabel('Shift+Space')).toBe('Shift+Space')
    expect(keyLabel('Ctrl+ArrowLeft')).toBe('Ctrl+Left arrow')
    expect(keyLabel('Shift++')).toBe('Shift++')
    expect(keyLabel('+')).toBe('+')
    expect(keyLabel('')).toBe('')
  })

  it('knows a lone modifier is not a pedal', () => {
    expect(isModifierOnly({ key: 'Shift' })).toBe(true)
    expect(isModifierOnly({ key: 'PageDown', shiftKey: true })).toBe(false)
  })

  it('uses Page Down and Page Up by default', () => {
    expect(turnDirection({ key: 'PageDown' }, 'page', none)).toBe(1)
    expect(turnDirection({ key: 'PageUp' }, 'page', none)).toBe(-1)
    expect(turnDirection({ key: 'ArrowDown' }, 'page', none)).toBe(0)
  })

  it('turns with the arrows when picked', () => {
    expect(turnDirection({ key: 'ArrowDown' }, 'updown', none)).toBe(1)
    expect(turnDirection({ key: 'ArrowUp' }, 'updown', none)).toBe(-1)
    expect(turnDirection({ key: 'ArrowRight' }, 'sideways', none)).toBe(1)
    expect(turnDirection({ key: 'ArrowLeft' }, 'sideways', none)).toBe(-1)
  })

  it('does not take a key with a modifier the pedal does not send', () => {
    expect(turnDirection({ key: 'PageDown', shiftKey: true }, 'page', none)).toBe(0)
    expect(turnDirection({ key: 'ArrowRight', ctrlKey: true }, 'sideways', none)).toBe(0)
  })

  it('uses the keys learned in Settings', () => {
    const custom = { next: 'Space', prev: 'Shift+Space' }
    expect(turnDirection({ key: ' ' }, 'custom', custom)).toBe(1)
    expect(turnDirection({ key: ' ', shiftKey: true }, 'custom', custom)).toBe(-1)
    expect(turnDirection({ key: 'PageDown' }, 'custom', custom)).toBe(0)
    expect(turnDirection({ key: ' ' }, 'custom', { next: '', prev: 'Space' })).toBe(-1)
    expect(turnDirection({ key: 'PageDown' }, 'custom', none)).toBe(0)
  })

  it('does nothing when off', () => {
    expect(keysFor('off', { next: 'Space', prev: 'Enter' })).toEqual(none)
    expect(turnDirection({ key: 'PageDown' }, 'off', none)).toBe(0)
  })
})

const rowsAt = (rows: Row[], top: number) => rows.find((r) => r.top === top)

describe('turning a page', () => {
  // 40 lines and 5 section titles: 1300px of song in a 400px window.
  const view = (scrollTop: number, rows = song(40)) => ({ scrollTop, clientHeight: 400, scrollHeight: 1300, rows })

  it('starts the next page on the first line that did not fit', () => {
    // A title (260-280) then lines 280-310 ... 370-400 fit; the line from 400 to 430 doesn't.
    expect(rowsAt(view(0).rows, 400)).toEqual({ top: 400, bottom: 430 })
    expect(nextPageTop(view(0))).toBe(400 - PAGE_PAD)
    // Scrolled a little, the line from 400 to 430 is cut off at 410 and starts the next page.
    expect(nextPageTop(view(10))).toBe(400 - PAGE_PAD)
  })

  it('keeps a section title with its first line', () => {
    // Section titles sit every 260px (8 lines and a title); the second is at 260-280.
    const rows = song(40)
    const title = rows.find((r, i) => r.heading && i > 0)!
    const top = nextPageTop({ scrollTop: title.top - 400 + 25, clientHeight: 400, scrollHeight: 1300, rows })!
    expect(top).toBe(title.top - PAGE_PAD)
  })

  it('turns a plain page when there are no lines to line up with', () => {
    expect(nextPageTop({ scrollTop: 0, clientHeight: 400, scrollHeight: 2000, rows: [] })).toBe(360)
    expect(prevPageTop({ scrollTop: 1000, clientHeight: 400, scrollHeight: 2000, rows: [] })).toBe(640)
  })

  it('never turns less than part of a page for a very tall line', () => {
    const rows: Row[] = [{ top: 0, bottom: 30 }, { top: 30, bottom: 900 }]
    expect(nextPageTop({ scrollTop: 0, clientHeight: 400, scrollHeight: 900, rows })).toBe(360)
  })

  it('stops at the end of the song', () => {
    expect(nextPageTop(view(900))).toBe(null)
    expect(nextPageTop(view(899))).toBe(null)
    expect(nextPageTop(view(850))).toBe(900)
    expect(nextPageTop({ scrollTop: 0, clientHeight: 400, scrollHeight: 300, rows: song(5) })).toBe(null)
  })

  it('goes back so the old top line ends near the bottom', () => {
    const rows = song(40)
    const top = prevPageTop(view(800, rows))!
    expect(top).toBeLessThan(800)
    expect(top + 400).toBeGreaterThanOrEqual(800)
    expect(rows.some((r) => r.top - PAGE_PAD === top)).toBe(true)
  })

  it('goes back to the very top from near it', () => {
    expect(prevPageTop(view(150))).toBe(0)
    expect(prevPageTop(view(0))).toBe(null)
    expect(prevPageTop(view(1))).toBe(null)
  })

  it('moves through the set at the ends of a song', () => {
    const can = () => true
    const cannot = () => false
    expect(pageTurn(1, view(0), can)).toEqual({ kind: 'scroll', top: 400 - PAGE_PAD })
    expect(pageTurn(1, view(900), can)).toEqual({ kind: 'song', step: 1 })
    expect(pageTurn(-1, view(0), can)).toEqual({ kind: 'song', step: -1 })
    expect(pageTurn(1, view(900), cannot)).toBe(null)
    expect(pageTurn(-1, view(0), cannot)).toBe(null)
  })

  it('moves a whole song at a time when the song does not scroll (Fit)', () => {
    expect(pageTurn(1, null, () => true)).toEqual({ kind: 'song', step: 1 })
    expect(pageTurn(-1, null, (s) => s === 1)).toBe(null)
  })

  it('reads every line once, page after page, to the end', () => {
    const rows = song(40)
    const seen = new Set<number>()
    let v = view(0, rows)
    for (let i = 0; i < 20; i++) {
      for (const r of rows) if (r.top >= v.scrollTop && r.bottom <= v.scrollTop + v.clientHeight) seen.add(r.top)
      const top = nextPageTop(v)
      if (top === null) break
      expect(top).toBeGreaterThan(v.scrollTop)
      v = { ...v, scrollTop: top }
    }
    expect(v.scrollTop).toBe(900)
    expect(seen.size).toBe(rows.length)
  })
})
