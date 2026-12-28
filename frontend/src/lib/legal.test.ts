import { describe, expect, it } from 'vitest'
import { hasPlaceholders, LEGAL } from './legal'

describe('legal page details', () => {
  it('keeps the draft notice while any detail is still a placeholder', () => {
    if (hasPlaceholders) expect(LEGAL.DRAFT).toBe(true)
  })

  it('has a contact email once the placeholder is filled in', () => {
    if (!LEGAL.contactEmail.startsWith('[')) expect(LEGAL.contactEmail).toMatch(/^[^@\s]+@[^@\s]+\.[^@\s]+$/)
  })
})
