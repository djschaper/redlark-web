// Details shown on the Privacy policy and Terms of use pages (views/LegalView.vue).
// The bracketed values are placeholders until the operator fills them in. While DRAFT is true, both
// pages say they are a draft under review; set it to false once the text has been reviewed.

export const LEGAL = {
  /** Who runs this Redlark server: a person's or organization's name. */
  operator: 'Derek Schaper',
  /** Where people can ask about their data or these terms. */
  contactEmail: 'derek.j.schaper@gmail.com',
  /** The day the current version took effect. */
  effective: 'December 28, 2026',
  /** How long backup copies of attached audio and PDF files are kept after they're deleted. */
  attachmentBackupDays: '30',
  /** The province whose laws govern the terms. */
  province: 'British Columbia',
  DRAFT: false,
}

/** True while any value above is still a placeholder. */
export const hasPlaceholders = Object.values(LEGAL).some((v) => typeof v === 'string' && v.startsWith('['))
