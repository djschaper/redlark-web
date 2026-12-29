import { describe, expect, it } from 'vitest'
import { webLink } from './webLink'

describe('webLink', () => {
  it('keeps ordinary web addresses', () => {
    expect(webLink('https://www.youtube.com/watch?v=abc')).toBe('https://www.youtube.com/watch?v=abc')
    expect(webLink(' http://youtu.be/abc ')).toBe('http://youtu.be/abc')
  })

  it('drops anything that could run in the page', () => {
    expect(webLink('javascript:alert(1)')).toBe('')
    expect(webLink('JavaScript:alert(1)')).toBe('')
    expect(webLink('data:text/html,<script>x</script>')).toBe('')
    expect(webLink('https://x.org/" onmouseover="x')).toBe('')
    expect(webLink(undefined)).toBe('')
  })
})
