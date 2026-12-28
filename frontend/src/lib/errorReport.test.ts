import { describe, expect, it } from 'vitest'
import { ApiError } from './api'
import { type ClientErrorReport, MAX_REPORTS, createReporter, isNoise, toReport } from './errorReport'

describe('errorReport', () => {
  it('turns a thrown error into a report with its name, message and stack', () => {
    const err = new TypeError("Cannot read properties of undefined (reading 'title')")
    const r = toReport(err, 'error', '/songs/1/edit')
    expect(r?.message).toBe("TypeError: Cannot read properties of undefined (reading 'title')")
    expect(r?.stack).toContain('TypeError')
    expect(r?.url).toBe('/songs/1/edit')
    expect(r?.source).toBe('error')
  })

  it('also takes strings and plain values', () => {
    expect(toReport('broken', 'unhandledrejection', '/')?.message).toBe('broken')
    expect(toReport({ code: 7 }, 'unhandledrejection', '/')?.message).toBe('{"code":7}')
  })

  it("doesn't send the API's own errors, which the user already sees", () => {
    expect(toReport(new ApiError(0, 'offline'), 'unhandledrejection', '/')).toBeNull()
    expect(toReport(new ApiError(500, 'Server error'), 'unhandledrejection', '/')).toBeNull()
  })

  it('skips noise from extensions and cross-origin scripts', () => {
    expect(isNoise('Script error.', '')).toBe(true)
    expect(isNoise('ResizeObserver loop completed with undelivered notifications.', '')).toBe(true)
    expect(isNoise('Error: x', 'at foo (chrome-extension://abc/content.js:1:1)')).toBe(true)
    expect(isNoise('Error: x', 'at foo (https://redlark.ca/assets/index.js:1:1)')).toBe(false)
  })

  it('cuts long messages short', () => {
    const r = toReport(new Error('x'.repeat(2000)), 'error', '/')
    expect(r!.message.length).toBe(500)
  })

  it('sends each distinct error once, and only a few per page load', () => {
    const sent: ClientErrorReport[] = []
    const report = createReporter((r) => sent.push(r))
    const err = new Error('same')
    report(toReport(err, 'error', '/'))
    report(toReport(err, 'error', '/'))
    expect(sent).toHaveLength(1)
    for (let i = 0; i < 20; i++) report(toReport(new Error(`error ${i}`), 'error', '/'))
    expect(sent).toHaveLength(MAX_REPORTS)
  })

  it('never throws when sending fails', () => {
    const report = createReporter(() => {
      throw new Error('network')
    })
    expect(() => report(toReport(new Error('x'), 'error', '/'))).not.toThrow()
  })
})
