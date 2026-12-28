// Details shown on the Privacy policy and Terms of use pages (views/LegalView.vue).
// The bracketed values are placeholders until the operator fills them in. While DRAFT is true, both
// pages say they are a draft under review; set it to false once the text has been reviewed.

export const LEGAL = {
  /** Who runs this Redlark server: a person's or organization's name. */
  operator: '[Operator name]',
  /** Where people can ask about their data or these terms. */
  contactEmail: '[contact email]',
  /** The day the current version took effect. */
  effective: '[Effective date]',
  /** How long backup copies of attached audio and PDF files are kept after they're deleted. */
  attachmentBackupDays: '[number of]',
  /** The province whose laws govern the terms. */
  province: 'British Columbia',
  DRAFT: true,
}

/** True while any value above is still a placeholder. */
export const hasPlaceholders = Object.values(LEGAL).some((v) => typeof v === 'string' && v.startsWith('['))
