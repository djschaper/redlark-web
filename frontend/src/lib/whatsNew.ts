// The What's new page, from CHANGELOG.md at the top of the repository, and the dot on the menu
// that shows until someone has opened it since the last change was added.
import { computed, ref } from 'vue'
import raw from '../../../CHANGELOG.md?raw'

export interface Change {
  title: string
  text: string
}

export interface ChangeDay {
  /** YYYY-MM-DD */
  date: string
  changes: Change[]
}

/**
 * Reads the changelog: a "## YYYY-MM-DD" heading per day and a "- **Title.** text" line per change,
 * which can carry on over indented lines. Comments and anything else are left out.
 */
export function parseChangelog(md: string): ChangeDay[] {
  const days: ChangeDay[] = []
  let current: Change | null = null
  for (const line of md.replace(/<!--[\s\S]*?-->/g, '').split(/\r?\n/)) {
    const heading = /^##\s+(\d{4}-\d{2}-\d{2})\b/.exec(line)
    if (heading) {
      days.push({ date: heading[1], changes: [] })
      current = null
      continue
    }
    const day = days[days.length - 1]
    if (!day) continue
    const item = /^[-*]\s+(.*)$/.exec(line)
    if (item) {
      current = { title: '', text: item[1].trim() }
      day.changes.push(current)
    } else if (current && /^\s+\S/.test(line)) {
      current.text = `${current.text} ${line.trim()}`
    } else {
      current = null
    }
  }
  for (const day of days) {
    for (const change of day.changes) {
      const bold = /^\*\*(.+?)\*\*\s*(.*)$/.exec(change.text)
      if (bold) {
        change.title = bold[1].trim()
        change.text = bold[2].trim()
      }
    }
  }
  return days.filter((d) => d.changes.length)
}

/** "December 28, 2026", in the reader's language. */
export function formatDay(date: string, locale?: string): string {
  const [y, m, d] = date.split('-').map(Number)
  return new Date(y, m - 1, d).toLocaleDateString(locale, { year: 'numeric', month: 'long', day: 'numeric' })
}

export const changelog = parseChangelog(raw)
const total = changelog.reduce((n, d) => n + d.changes.length, 0)

// How many changes there were when What's new was last opened on this device. New ones are added
// at the top, so the first (total - seen) are the ones not seen yet.
const LS_SEEN = 'redlark.whatsNewSeen'

function readSeen(): number | null {
  try {
    const v = localStorage.getItem(LS_SEEN)
    return v === null ? null : Number(v) || 0
  } catch {
    return null
  }
}

const seen = ref<number | null>(readSeen())

/** Changes added since What's new was last opened (all of them for someone who never has). */
export const unseenCount = computed(() => Math.max(0, total - (seen.value ?? 0)))

/**
 * Marks everything as seen, and says how many changes were new, to label them on the page.
 * Someone opening it for the first time gets no labels, since everything would have one.
 */
export function markSeen(): number {
  const fresh = seen.value === null ? 0 : unseenCount.value
  seen.value = total
  try {
    localStorage.setItem(LS_SEEN, String(total))
  } catch {
    /* private mode */
  }
  return fresh
}
