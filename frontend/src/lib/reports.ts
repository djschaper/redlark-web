// Song usage report for a date range (backend: redlark/api/reports.py).
import { ApiError, type DownloadedFile } from './api'

export interface UsageSong {
  title: string
  ccli: string
  author: string
  copyright: string
  song_id: string
  in_library: boolean
  uses: number
  dates: string[]
}

export interface UsageSet {
  id: string
  name: string
  date: string
  songs: string[]
}

export interface UsageReport {
  start: string
  end: string
  songs: UsageSong[]
  sets: UsageSet[]
  undated_sets: string[]
  missing_numbers: number
}

function reportUrl(libId: string, start: string, end: string, format: 'json' | 'csv' | 'html', name = ''): string {
  const params = new URLSearchParams({ start, end, format })
  if (name) params.set('name', name)
  return `/api/libraries/${encodeURIComponent(libId)}/reports/usage?${params}`
}

async function get(url: string): Promise<Response> {
  const res = await fetch(url, { credentials: 'same-origin' })
  if (!res.ok) {
    let detail = res.statusText
    try {
      const data = await res.json()
      detail = typeof data.detail === 'string' ? data.detail : 'Check the dates'
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, detail)
  }
  return res
}

export const reports = {
  usage: async (libId: string, start: string, end: string): Promise<UsageReport> =>
    (await get(reportUrl(libId, start, end, 'json'))).json(),
  usageCsv: async (libId: string, start: string, end: string): Promise<DownloadedFile> => ({
    blob: await (await get(reportUrl(libId, start, end, 'csv'))).blob(),
    filename: `Song usage ${start} to ${end}.csv`,
  }),
  usageHtml: async (libId: string, start: string, end: string, name: string): Promise<string> =>
    (await get(reportUrl(libId, start, end, 'html', name))).text(),
}

/** ISO date (YYYY-MM-DD) in local time. */
export function isoDate(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

/** The default range: the last 6 months up to today, matching CCLI's 6-month print reporting periods. */
export function lastSixMonths(today = new Date()): { start: string; end: string } {
  const start = new Date(today.getFullYear(), today.getMonth() - 6, today.getDate() + 1)
  return { start: isoDate(start), end: isoDate(today) }
}

/** "2026-07-05" -> "Jul 5, 2026" */
export function formatDate(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(y, m - 1, d).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' })
}
