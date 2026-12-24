import type { SetSummary } from './types'

/** The date at the start of a set's name ('2026-12-27' or '2026-12-27 Christmas'), as the server reads it. */
export function setDate(name: string): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(name.trim())
  if (!m) return null
  const [y, mo, d] = [Number(m[1]), Number(m[2]), Number(m[3])]
  const day = new Date(Date.UTC(y, mo - 1, d))
  if (day.getUTCFullYear() !== y || day.getUTCMonth() !== mo - 1 || day.getUTCDate() !== d) return null
  return `${m[1]}-${m[2]}-${m[3]}`
}

/** Today's date on this device, as YYYY-MM-DD. */
export function localToday(now = new Date()): string {
  const p = (n: number) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`
}

/**
 * The sets to keep on the device: the next few dated sets from today on, plus the most recent
 * past one (last week's is often looked at again). A library with no dated sets keeps the ones
 * changed most recently instead.
 */
export function pickOfflineSets(sets: SetSummary[], today: string, upcoming = 4): SetSummary[] {
  const dated = sets
    .map((s) => ({ s, date: setDate(s.name) }))
    .filter((x): x is { s: SetSummary; date: string } => x.date !== null)
  if (!dated.length) {
    return [...sets].sort((a, b) => b.last_modified.localeCompare(a.last_modified)).slice(0, 3)
  }
  const byDate = (a: { s: SetSummary; date: string }, b: { s: SetSummary; date: string }) =>
    a.date.localeCompare(b.date) || a.s.name.localeCompare(b.s.name)
  const next = dated.filter((x) => x.date >= today).sort(byDate).slice(0, upcoming)
  const last = dated.filter((x) => x.date < today).sort(byDate).at(-1)
  return [...(last ? [last] : []), ...next].map((x) => x.s)
}
