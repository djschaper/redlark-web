// A set's name defaults to its date (YYYY-MM-DD). The name can be changed (a suffix like
// "2026-12-24 Late", or something else entirely) and the set keeps its date either way.

/** The name after the date changes from `oldDate` to `newDate`: a name that is still the date, or
 * starts with it, follows the new date; a name of the person's own stays as it is. */
export function nameForDate(name: string, oldDate: string, newDate: string): string {
  const n = name.trim()
  if (!n || n === oldDate) return newDate
  if (oldDate && name.startsWith(oldDate)) return newDate + name.slice(oldDate.length)
  return name
}

/** The name a set is saved under: the one typed, else its date. */
export function savedName(name: string, date: string): string {
  return name.trim() || date
}

/** Whether a list should show the date beside the name (it doesn't when the name already starts with it). */
export function dateBesideName(name: string, date: string): boolean {
  return !!date && !name.trim().startsWith(date)
}

/** "Dec 24, 2026" for 2026-12-24, in the reader's language. */
export function formatSetDate(date: string, locale?: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(date)
  if (!m) return date
  const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]))
  return d.toLocaleDateString(locale, { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' })
}
