import { describe, expect, it } from 'vitest'
import { changelog, formatDay, parseChangelog } from './whatsNew'

describe('parseChangelog', () => {
  it('reads days and changes, newest first as written', () => {
    const md = [
      '# What is new',
      '<!-- how to add one:',
      '## 2000-01-01',
      '- **Example.** Not a real change.',
      '-->',
      '',
      '## 2026-12-28',
      '- **Send feedback.** From the menu, wherever you are.',
      '- **A long one.** It carries on',
      '  over the next line.',
      '',
      '## 2026-12-27 A busy day',
      '- No title here',
    ].join('\n')
    expect(parseChangelog(md)).toEqual([
      {
        date: '2026-12-28',
        changes: [
          { title: 'Send feedback.', text: 'From the menu, wherever you are.' },
          { title: 'A long one.', text: 'It carries on over the next line.' },
        ],
      },
      { date: '2026-12-27', changes: [{ title: '', text: 'No title here' }] },
    ])
  })

  it('leaves out days with no changes and text before the first day', () => {
    expect(parseChangelog('- stray\n## 2026-12-01\n\n## 2026-11-30\n- **One.** x')).toEqual([
      { date: '2026-11-30', changes: [{ title: 'One.', text: 'x' }] },
    ])
  })
})

describe('the changelog in the repository', () => {
  it('has days newest first, each with titled changes', () => {
    expect(changelog.length).toBeGreaterThan(0)
    const dates = changelog.map((d) => d.date)
    expect([...dates].sort().reverse()).toEqual(dates)
    expect(new Set(dates).size).toBe(dates.length)
    for (const day of changelog) {
      expect(day.date).toMatch(/^\d{4}-\d{2}-\d{2}$/)
      for (const c of day.changes) {
        expect(c.title).not.toBe('')
        expect(c.text).not.toBe('')
      }
    }
  })
})

describe('formatDay', () => {
  it('writes the date out', () => {
    expect(formatDay('2026-12-28', 'en-US')).toBe('December 28, 2026')
  })
})
