import { ref, watch } from 'vue'

/**
 * Bluetooth page turners (foot pedals and hand clickers). Nearly all of them connect as a keyboard
 * and send one key per pedal: Page Down and Page Up, the arrow keys, or whatever the device is set
 * to. Settings picks which keys turn pages (kept on this device), and the song preview turns a page
 * at a time with them, moving on to the next song in the set at the end of one (PreviewPanel.vue).
 *
 * The decisions are here, free of the DOM, so they can be tested.
 */

/** Which keys turn pages: a common pair, the user's own (learned in Settings), or none. */
export type TurnerKeys = 'page' | 'updown' | 'sideways' | 'custom' | 'off'

/** The keys each common setting uses, as keyName() writes them. */
export const PRESET_KEYS: Record<Exclude<TurnerKeys, 'custom' | 'off'>, { next: string; prev: string }> = {
  page: { next: 'PageDown', prev: 'PageUp' },
  updown: { next: 'ArrowDown', prev: 'ArrowUp' },
  sideways: { next: 'ArrowRight', prev: 'ArrowLeft' },
}

const LS_MODE = 'redlark.pageTurner'
const LS_CUSTOM = 'redlark.pageTurnerKeys'
const MODES: TurnerKeys[] = ['page', 'updown', 'sideways', 'custom', 'off']

function get(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null // no storage (private mode, tests)
  }
}

function set(key: string, value: string): void {
  try {
    localStorage.setItem(key, value)
  } catch {
    /* private mode */
  }
}

function storedCustom(): { next: string; prev: string } {
  try {
    const v = JSON.parse(get(LS_CUSTOM) || '{}')
    return { next: typeof v.next === 'string' ? v.next : '', prev: typeof v.prev === 'string' ? v.prev : '' }
  } catch {
    return { next: '', prev: '' }
  }
}

const storedMode = get(LS_MODE) as TurnerKeys | null
// Page Down and Page Up unless Settings picks others: the most common pair, and no other shortcut uses them.
export const turnerKeys = ref<TurnerKeys>(storedMode && MODES.includes(storedMode) ? storedMode : 'page')
export const customKeys = ref<{ next: string; prev: string }>(storedCustom())

watch(turnerKeys, (v) => set(LS_MODE, v))
watch(customKeys, (v) => set(LS_CUSTOM, JSON.stringify(v)), { deep: true })

/** The parts of a key press we look at (a KeyboardEvent has them all). */
export interface KeyLike {
  key: string
  code?: string
  keyCode?: number
  shiftKey?: boolean
  ctrlKey?: boolean
  altKey?: boolean
  metaKey?: boolean
}

const MODIFIERS = new Set(['Shift', 'Control', 'Alt', 'Meta', 'AltGraph', 'CapsLock', 'Fn', 'OS'])

/** Whether a key press is only a modifier going down (not a key to learn). */
export function isModifierOnly(e: KeyLike): boolean {
  return MODIFIERS.has(e.key)
}

/**
 * A name for a key press, with any modifiers held: "PageDown", "Shift+Space", "Ctrl+ArrowRight".
 * A key the browser can't name falls back to its physical key or its number, so any pedal can be
 * learned.
 */
export function keyName(e: KeyLike): string {
  let key = e.key === ' ' ? 'Space' : e.key
  if (!key || key === 'Unidentified' || key === 'Process') {
    key = e.code && e.code !== 'Unidentified' ? e.code : `Key${e.keyCode ?? 0}`
  }
  if (key.length === 1) key = key.toUpperCase()
  const mods = [e.ctrlKey && 'Ctrl', e.altKey && 'Alt', e.metaKey && 'Meta', e.shiftKey && 'Shift'].filter(Boolean)
  return [...mods, key].join('+')
}

const LABELS: Record<string, string> = {
  PageDown: 'Page Down',
  PageUp: 'Page Up',
  ArrowDown: 'Down arrow',
  ArrowUp: 'Up arrow',
  ArrowRight: 'Right arrow',
  ArrowLeft: 'Left arrow',
  MediaTrackNext: 'Next track',
  MediaTrackPrevious: 'Previous track',
  MediaPlayPause: 'Play/Pause',
  AudioVolumeUp: 'Volume up',
  AudioVolumeDown: 'Volume down',
}

/** A key name from keyName() as people read it: "Page Down", "Shift+Space". */
export function keyLabel(name: string): string {
  if (!name) return ''
  // The last part is the key; a plus key is itself named "+", so "Shift++" is Shift and plus.
  const plus = name === '+' || name.endsWith('++')
  const key = plus ? '+' : name.slice(name.lastIndexOf('+') + 1)
  const rest = name.slice(0, name.length - key.length).replace(/\+$/, '')
  const mods = rest ? rest.split('+') : []
  return [...mods, LABELS[key] ?? key].join('+')
}

/** The keys that turn to the next and previous page, for a setting. */
export function keysFor(mode: TurnerKeys, custom: { next: string; prev: string }): { next: string; prev: string } {
  if (mode === 'off') return { next: '', prev: '' }
  if (mode === 'custom') return custom
  return PRESET_KEYS[mode]
}

/** Which way a key press turns: 1 (next page), -1 (previous page) or 0 (not a page turner key). */
export function turnDirection(e: KeyLike, mode: TurnerKeys, custom: { next: string; prev: string }): -1 | 0 | 1 {
  const keys = keysFor(mode, custom)
  if (!keys.next && !keys.prev) return 0
  const name = keyName(e)
  if (keys.next && name === keys.next) return 1
  if (keys.prev && name === keys.prev) return -1
  return 0
}

/** A row of the song as the page turner sees it: a line of lyrics and chords, or a section's title. */
export interface Row {
  top: number // px from the top of the scrolled content
  bottom: number
  heading?: boolean
}

export interface ScrollView {
  scrollTop: number
  clientHeight: number
  scrollHeight: number
  rows: Row[] // in the song's order
}

/** Within this many px of the top or bottom counts as there. */
const EDGE = 2
/** A little room above the first line of a new page, so it doesn't touch the edge. */
export const PAGE_PAD = 8
/** Without lines to line up with, this much of the old page stays in view (px, or a tenth of it). */
const overlap = (h: number) => Math.min(48, Math.round(h * 0.1))
/** Lining up with a line never turns less than this share of a page (a very tall line, say). */
const MIN_TURN = 0.4

/**
 * Where the next page starts, or null at the end of the song. The first line that doesn't fit in
 * full becomes the top of the next page (with its section's title when the title still fits), so
 * nothing is skipped and little is read twice.
 */
export function nextPageTop({ scrollTop, clientHeight, scrollHeight, rows }: ScrollView): number | null {
  const maxTop = Math.max(0, scrollHeight - clientHeight)
  if (scrollTop >= maxTop - EDGE) return null
  const bottom = scrollTop + clientHeight
  let target = bottom - overlap(clientHeight)
  let cut = -1
  for (let i = 0; i < rows.length; i++) {
    if (rows[i].bottom > bottom + 1 && (cut < 0 || rows[i].top < rows[cut].top)) cut = i
  }
  if (cut >= 0) {
    // Keep a section's title with its first line.
    let start = rows[cut].top
    const before = rows[cut - 1]
    if (before?.heading && before.bottom <= rows[cut].top + 1 && before.top - scrollTop >= clientHeight * MIN_TURN) {
      start = before.top
    }
    const top = start - PAGE_PAD
    if (top <= bottom && top - scrollTop >= clientHeight * MIN_TURN) target = top
  }
  return Math.min(Math.round(target), maxTop)
}

/**
 * Where the previous page starts, or null at the top of the song. The line that was at the top
 * ends up near the bottom, lined up so the new top starts on a whole line.
 */
export function prevPageTop({ scrollTop, clientHeight, rows }: ScrollView): number | null {
  if (scrollTop <= EDGE) return null
  const page = scrollTop - clientHeight + overlap(clientHeight)
  let target = page
  let first: number | null = null
  for (const r of rows) {
    if (r.top - PAGE_PAD >= page - 1 && (first === null || r.top < first)) first = r.top
  }
  if (first !== null) {
    const top = first - PAGE_PAD
    if (scrollTop - top >= clientHeight * MIN_TURN) target = top
  }
  return Math.max(0, Math.round(target))
}

export type Turn = { kind: 'scroll'; top: number } | { kind: 'song'; step: -1 | 1 } | null

/**
 * What a press of the page turner does: scroll the song a page, or, at its end (start), move to the
 * next (previous) song in the set. `view` is null when the song doesn't scroll (Fit, sheet music),
 * so each press moves a whole song.
 */
export function pageTurn(dir: -1 | 1, view: ScrollView | null, canGo: (step: -1 | 1) => boolean): Turn {
  if (view) {
    const top = dir > 0 ? nextPageTop(view) : prevPageTop(view)
    if (top !== null) return { kind: 'scroll', top }
  }
  return canGo(dir) ? { kind: 'song', step: dir } : null
}
