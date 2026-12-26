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

/** How a set reads in the list: the date, with the name after it in parentheses, or just the name
 * when it starts with the date (or the set has no date). */
export function setLabel(name: string, date: string): string {
  const n = name.trim()
  if (!date || n.startsWith(date)) return n
  return n ? `${date} (${n})` : date
}

/** Whether a set's name is one of the person's own rather than its date. */
export function hasOwnName(name: string, date: string): boolean {
  return !!name.trim() && name.trim() !== date
}
