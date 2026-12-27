import { computed, ref, watch } from 'vue'
import { chordColor, customChord } from './chordColor'

/**
 * Color themes, chosen in Settings and kept on this device. A theme is an accent (buttons, links,
 * highlights and, by default, chords) and a header color (the bar across the top). Redlark works out
 * the rest from those two, for light and for dark mode, keeping text readable against the
 * backgrounds it sits on. "Custom" lets the user pick both colors themselves.
 *
 * The default theme changes nothing: main.css already holds its colors. Any other theme, and a
 * custom chord color, go in a <style> element that overrides main.css's variables (see applyColors).
 */

export interface Palette {
  accent: string
  header: string
}

export interface ThemePreset extends Palette {
  id: string
  name: string
}

export const DEFAULT_THEME = 'blue'

export const PRESETS: ThemePreset[] = [
  { id: 'blue', name: 'Blue', accent: '#1f78a8', header: '#1d2838' },
  { id: 'teal', name: 'Teal', accent: '#0e7c7b', header: '#15302f' },
  { id: 'green', name: 'Green', accent: '#2f7d3b', header: '#1c2b20' },
  { id: 'purple', name: 'Purple', accent: '#6a4fc0', header: '#241f3a' },
  { id: 'rose', name: 'Rose', accent: '#b8336f', header: '#2c1a24' },
  { id: 'red', name: 'Red', accent: '#b8323f', header: '#2d1b20' },
  { id: 'orange', name: 'Orange', accent: '#b35a00', header: '#2e2316' },
  { id: 'graphite', name: 'Graphite', accent: '#4b5a6b', header: '#1c2128' },
]

export type ThemeId = string // a preset's id, or 'custom'

// --- Color math -------------------------------------------------------------------------------

type Rgb = [number, number, number]

/** '#abc' or '#aabbcc' (any case) as '#aabbcc', or null when it isn't a color. */
export function normalizeHex(v: unknown): string | null {
  if (typeof v !== 'string') return null
  const m = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(v.trim())
  if (!m) return null
  const h = m[1].length === 3 ? [...m[1]].map((c) => c + c).join('') : m[1]
  return '#' + h.toLowerCase()
}

function rgb(hex: string): Rgb {
  const h = normalizeHex(hex) ?? '#000000'
  return [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)) as Rgb
}

function hex([r, g, b]: Rgb): string {
  return '#' + [r, g, b].map((c) => Math.round(Math.min(255, Math.max(0, c))).toString(16).padStart(2, '0')).join('')
}

/** WCAG relative luminance, 0 (black) to 1 (white). */
export function luminance(color: string): number {
  const [r, g, b] = rgb(color).map((c) => {
    const s = c / 255
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

/** WCAG contrast ratio between two colors, 1 to 21. */
export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

/** `a` with the share `t` (0 to 1) of `b` mixed in. */
export function mix(a: string, b: string, t: number): string {
  const x = rgb(a)
  const y = rgb(b)
  return hex([0, 1, 2].map((i) => x[i] + (y[i] - x[i]) * t) as Rgb)
}

function toHsl(color: string): [number, number, number] {
  const [r, g, b] = rgb(color).map((c) => c / 255)
  const max = Math.max(r, g, b)
  const min = Math.min(r, g, b)
  const l = (max + min) / 2
  if (max === min) return [0, 0, l]
  const d = max - min
  const s = l > 0.5 ? d / (2 - max - min) : d / (max + min)
  const h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4
  return [h / 6, s, l]
}

function fromHsl(h: number, s: number, l: number): string {
  if (s === 0) return hex([l * 255, l * 255, l * 255])
  const q = l < 0.5 ? l * (1 + s) : l + s - l * s
  const p = 2 * l - q
  const f = (t: number) => {
    t = (t + 1) % 1
    if (t < 1 / 6) return p + (q - p) * 6 * t
    if (t < 1 / 2) return q
    if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6
    return p
  }
  return hex([f(h + 1 / 3) * 255, f(h) * 255, f(h - 1 / 3) * 255])
}

/** The same hue, lighter (amount > 0) or darker (amount < 0), in HSL lightness. */
export function shade(color: string, amount: number): string {
  const [h, s, l] = toHsl(color)
  return fromHsl(h, s, Math.min(1, Math.max(0, l + amount)))
}

/**
 * `color`, made darker (on a light background) or lighter (on a dark one) only as far as it needs
 * to reach the contrast `ratio` against `bg`. Keeps the hue, so it still reads as the chosen color.
 */
export function readable(color: string, bg: string, ratio: number): string {
  let c = normalizeHex(color) ?? '#000000'
  const step = luminance(bg) > 0.18 ? -0.02 : 0.02
  for (let i = 0; i < 50 && contrast(c, bg) < ratio; i++) c = shade(c, step)
  return c
}

function rgba(color: string, alpha: number): string {
  const [r, g, b] = rgb(color)
  return `rgba(${r}, ${g}, ${b}, ${alpha})`
}

// --- Theme colors ------------------------------------------------------------------------------

// The backgrounds that accent colors sit on (main.css).
const LIGHT_SURFACE = '#ffffff'
const DARK_SURFACE = '#161d26'
const LIGHT_SHEET = '#ffffff'
const DARK_SHEET = '#1f1f1f'
const WHITE = '#ffffff'
const INK = '#0b1118'

function onColor(bg: string): string {
  return contrast(bg, WHITE) >= contrast(bg, INK) ? WHITE : INK
}

/** The accent for one mode: what buttons, links and chords in the theme color use. */
export function accentFor(accent: string, dark: boolean): string {
  if (!dark) return readable(accent, LIGHT_SURFACE, 3)
  const [h, s, l] = toHsl(accent)
  return readable(fromHsl(h, s * 0.85, Math.max(l, 0.55)), DARK_SURFACE, 6)
}

/** main.css's color variables for a palette in light or dark mode. */
export function themeVars(p: Palette, dark: boolean): Record<string, string> {
  const accent = accentFor(p.accent, dark)
  const surface = dark ? DARK_SURFACE : LIGHT_SURFACE
  const soft = dark ? mix(accent, surface, 0.76) : mix(accent, WHITE, 0.88)
  const header = dark ? mix(readable(p.header, WHITE, 7), '#000000', 0.55) : readable(p.header, WHITE, 7)
  return {
    '--accent': accent,
    '--accent-hover': shade(accent, dark ? 0.07 : -0.07),
    '--on-accent': onColor(accent),
    '--accent-soft': soft,
    '--accent-text': readable(dark ? mix(accent, WHITE, 0.3) : accent, soft, dark ? 7 : 4.5),
    '--focus-ring': rgba(accent, dark ? 0.35 : 0.28),
    '--row-hover': rgba(accent, dark ? 0.1 : 0.07),
    '--header-bg': header,
    '--header-muted': readable(mix(header, WHITE, dark ? 0.62 : 0.68), header, 4.5),
  }
}

/** The chord color for one mode, for a color the user picked: readable on the song sheet. */
export function chordFor(color: string, dark: boolean): string {
  return dark ? readable(color, DARK_SHEET, 4.5) : readable(color, LIGHT_SHEET, 3)
}

// Chords with a capo on are amber, or purple when the chords' own color is close to amber
// (the Orange or Red theme, or a custom chord color like them), so the two always look different.
const CAPO_AMBER = '#b35a00'
const CAPO_PURPLE = '#7048c8'

function hueGap(a: string, b: string): number {
  const d = Math.abs(toHsl(a)[0] - toHsl(b)[0]) * 360
  return Math.min(d, 360 - d)
}

/** The capo chord color for one mode, given the color the chords have without a capo. */
export function capoChordFor(chord: string, dark: boolean): string {
  const [, s] = toHsl(chord)
  const base = s > 0.2 && hueGap(chord, CAPO_AMBER) < 45 ? CAPO_PURPLE : CAPO_AMBER
  if (!dark) return readable(base, LIGHT_SHEET, 4.5)
  const [h, sat, l] = toHsl(base)
  return readable(fromHsl(h, sat, Math.max(l, 0.62)), DARK_SHEET, 6)
}

// --- The user's choice, kept on this device ---------------------------------------------------

const LS_KEY = 'redlark.colors'

interface Stored {
  theme: ThemeId
  accent: string | null
  header: string | null
}

function load(): Stored {
  const none: Stored = { theme: DEFAULT_THEME, accent: null, header: null }
  try {
    const v = JSON.parse(localStorage.getItem(LS_KEY) || 'null')
    if (!v || typeof v !== 'object') return none
    const theme = v.theme === 'custom' || PRESETS.some((p) => p.id === v.theme) ? v.theme : DEFAULT_THEME
    return { theme, accent: normalizeHex(v.accent), header: normalizeHex(v.header) }
  } catch {
    return none // no storage (private mode, tests) or nothing saved
  }
}

const saved = load()
/** The theme: a preset's id or 'custom'. */
export const colorTheme = ref<ThemeId>(saved.theme)
/** The custom accent and header, null until the user first picks Custom. */
export const customAccent = ref<string | null>(saved.accent)
export const customHeader = ref<string | null>(saved.header)

watch([colorTheme, customAccent, customHeader], ([theme, accent, header]) => {
  try {
    localStorage.setItem(LS_KEY, JSON.stringify({ theme, accent, header }))
  } catch {
    /* private mode */
  }
})

export function preset(id: string): ThemePreset {
  return PRESETS.find((p) => p.id === id) ?? PRESETS[0]
}

/** The two colors in use now. */
export const palette = computed<Palette>(() => {
  if (colorTheme.value !== 'custom') return preset(colorTheme.value)
  const base = preset(DEFAULT_THEME)
  return { accent: customAccent.value ?? base.accent, header: customHeader.value ?? base.header }
})

/** Switch theme. Picking Custom the first time starts from the colors in use. */
export function pickTheme(id: ThemeId): void {
  if (id === 'custom') {
    if (customAccent.value === null) customAccent.value = palette.value.accent
    if (customHeader.value === null) customHeader.value = palette.value.header
  }
  colorTheme.value = id
}

/** Whether the colors in use are Redlark's own (nothing to override). */
export function isDefaultPalette(p: Palette = palette.value): boolean {
  const base = preset(DEFAULT_THEME)
  return p.accent === base.accent && p.header === base.header
}

/**
 * Chord colors for exported pages, PDFs and printouts, light then dark, or null for Redlark's own
 * blue (the default, which the exported page already has).
 */
export function exportChordColors(): [string, string] | null {
  if (chordColor.value === 'custom') return [chordFor(customChord.value, false), chordFor(customChord.value, true)]
  if (isDefaultPalette()) return null
  return [accentFor(palette.value.accent, false), accentFor(palette.value.accent, true)]
}

/** The CSS that overrides main.css for the colors in use, or '' when there's nothing to change. */
export function colorsCss(): string {
  const p = palette.value
  const light: Record<string, string> = isDefaultPalette(p) ? {} : themeVars(p, false)
  const dark: Record<string, string> = isDefaultPalette(p) ? {} : themeVars(p, true)
  if (chordColor.value === 'custom') {
    light['--sheet-chord'] = chordFor(customChord.value, false)
    dark['--sheet-chord'] = chordFor(customChord.value, true)
  }
  // The capo chord color only needs setting when it isn't main.css's amber.
  const chord = chordColor.value === 'custom' ? customChord.value : p.accent
  if (capoChordFor(chord, false) !== capoChordFor(preset(DEFAULT_THEME).accent, false)) {
    light['--capo-chord'] = capoChordFor(chord, false)
    dark['--capo-chord'] = capoChordFor(chord, true)
  }
  const block = (sel: string, vars: Record<string, string>) =>
    `${sel} {\n${Object.entries(vars)
      .map(([k, v]) => `  ${k}: ${v};\n`)
      .join('')}}\n`
  if (!Object.keys(light).length) return ''
  // Doubled selectors outrank main.css's :root and .dark wherever its stylesheet is loaded. Dark
  // comes last so it wins on <html>, which has both. #app-root also has .dark (see App.vue).
  let css = block(':root:root', light) + block('.dark.dark', dark)
  if (!isDefaultPalette(p)) css += headerExtras(p)
  return css
}

/**
 * Two spots on the header keep fixed colors in their own components: the profile picture's circle
 * (NavHeader.vue) and the count on the phone's Set tab (HomeView.vue). For another theme they follow
 * the header and the accent instead. Both sit on the header, so one set of colors serves both modes.
 */
function headerExtras(p: Palette): string {
  const header = themeVars(p, false)['--header-bg']
  const badge = accentFor(p.accent, false)
  return (
    `#app-root .avatar { background: ${mix(header, WHITE, 0.16)}; }\n` +
    `#app-root #profile-icon:hover .avatar { background: ${mix(header, WHITE, 0.24)}; }\n` +
    `#app-root .tab-bar .badge { background: ${badge}; color: ${onColor(badge)}; }\n`
  )
}

/** Header color for the browser's own bar (the theme-color meta tag). */
export function browserBarColor(dark: boolean): string {
  const p = palette.value
  if (isDefaultPalette(p)) return dark ? '#0a0e14' : '#1d2838' // as in App.vue
  return themeVars(p, dark)['--header-bg']
}

const STYLE_ID = 'redlark-colors'

/** Put the colors in use on the page. Call again whenever they or dark mode change. */
export function applyColors(dark: boolean): void {
  if (typeof document === 'undefined') return
  let el = document.getElementById(STYLE_ID) as HTMLStyleElement | null
  if (!el) {
    el = document.createElement('style')
    el.id = STYLE_ID
    document.head.appendChild(el)
  }
  const css = colorsCss()
  if (el.textContent !== css) el.textContent = css
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', browserBarColor(dark))
}
