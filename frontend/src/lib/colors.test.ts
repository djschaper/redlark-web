import { afterEach, describe, expect, it } from 'vitest'
import { chordColor, customChord } from './chordColor'
import {
  accentFor,
  capoChordFor,
  colorsCss,
  colorTheme,
  contrast,
  customAccent,
  customHeader,
  DEFAULT_THEME,
  exportChordColors,
  normalizeHex,
  palette,
  pickTheme,
  PRESETS,
  readable,
  themeVars,
} from './colors'

afterEach(() => {
  colorTheme.value = DEFAULT_THEME
  customAccent.value = null
  customHeader.value = null
  chordColor.value = 'accent'
})

describe('color math', () => {
  it('reads hex colors', () => {
    expect(normalizeHex('#ABC')).toBe('#aabbcc')
    expect(normalizeHex('1f78a8')).toBe('#1f78a8')
    expect(normalizeHex('blue')).toBeNull()
    expect(normalizeHex(undefined)).toBeNull()
  })

  it('measures contrast like WCAG', () => {
    expect(contrast('#000000', '#ffffff')).toBeCloseTo(21, 0)
    expect(contrast('#ffffff', '#ffffff')).toBeCloseTo(1, 5)
  })

  it('darkens or lightens a color only as far as it needs to', () => {
    expect(readable('#1f78a8', '#ffffff', 3)).toBe('#1f78a8')
    const yellow = readable('#ffee00', '#ffffff', 4.5)
    expect(contrast(yellow, '#ffffff')).toBeGreaterThanOrEqual(4.5)
    const navy = readable('#102040', '#161d26', 4.5)
    expect(contrast(navy, '#161d26')).toBeGreaterThanOrEqual(4.5)
  })
})

describe('themes', () => {
  it('keeps the default theme to main.css', () => {
    expect(colorsCss()).toBe('')
    expect(exportChordColors()).toBeNull()
  })

  it('keeps text readable in every preset, light and dark', () => {
    for (const p of PRESETS) {
      for (const dark of [false, true]) {
        const v = themeVars(p, dark)
        const surface = dark ? '#161d26' : '#ffffff'
        expect(contrast(v['--on-accent'], v['--accent']), `${p.id} button text`).toBeGreaterThanOrEqual(4.5)
        expect(contrast(v['--accent-text'], v['--accent-soft']), `${p.id} accent text`).toBeGreaterThanOrEqual(4.5)
        expect(contrast(v['--accent'], surface), `${p.id} accent`).toBeGreaterThanOrEqual(3)
        expect(contrast('#ffffff', v['--header-bg']), `${p.id} header`).toBeGreaterThanOrEqual(7)
        expect(contrast(v['--header-muted'], v['--header-bg']), `${p.id} header muted`).toBeGreaterThanOrEqual(4.5)
      }
    }
  })

  it('makes a very light custom accent usable', () => {
    const v = themeVars({ accent: '#ffff66', header: '#ffffff' }, false)
    expect(contrast(v['--accent'], '#ffffff')).toBeGreaterThanOrEqual(3)
    expect(contrast('#ffffff', v['--header-bg'])).toBeGreaterThanOrEqual(7)
  })

  it('overrides main.css for another theme, light and dark', () => {
    colorTheme.value = 'red'
    const css = colorsCss()
    expect(css).toContain(':root:root {')
    expect(css).toContain('.dark.dark {')
    expect(css).toContain(`--accent: ${accentFor('#b8323f', false)};`)
    expect(exportChordColors()).toEqual([accentFor('#b8323f', false), accentFor('#b8323f', true)])
  })

  it('starts Custom from the theme in use', () => {
    colorTheme.value = 'green'
    pickTheme('custom')
    expect(customAccent.value).toBe('#2f7d3b')
    expect(palette.value.header).toBe('#1c2b20')
    customAccent.value = '#123456'
    pickTheme('teal')
    pickTheme('custom')
    expect(customAccent.value).toBe('#123456') // kept from before
  })

  it('uses a custom chord color in the app and in exports', () => {
    chordColor.value = 'custom'
    customChord.value = '#c0392b'
    expect(colorsCss()).toContain('--sheet-chord: #c0392b;')
    const [light, dark] = exportChordColors()!
    expect(light).toBe('#c0392b')
    expect(contrast(dark, '#1f1f1f')).toBeGreaterThanOrEqual(4.5)
  })
})

describe('capo chord color', () => {
  const rgbOf = (c: string) => {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16))
    return { r, g, b }
  }
  it('is amber beside blue chords, and purple beside orange or red ones', () => {
    const amber = rgbOf(capoChordFor('#1f78a8', false))
    expect(amber.r).toBeGreaterThan(amber.b)
    for (const chord of ['#b35a00', '#b8323f']) {
      const purple = rgbOf(capoChordFor(chord, false))
      expect(purple.b).toBeGreaterThan(purple.g)
    }
  })
  it('stays readable on the song sheet in light and dark', () => {
    expect(contrast(capoChordFor('#1f78a8', false), '#ffffff')).toBeGreaterThanOrEqual(4.5)
    expect(contrast(capoChordFor('#b35a00', true), '#1f1f1f')).toBeGreaterThanOrEqual(6)
  })
})
