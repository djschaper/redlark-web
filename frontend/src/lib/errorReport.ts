/**
 * Sends errors from people's browsers to the server (/api/client-errors), which logs them and
 * passes them on to Sentry when the server has it set up. Nothing here is shown to the user.
 */
import type { App } from 'vue'
import { ApiError } from './api'
import { isReloading } from './staleBuild'

export interface ClientErrorReport {
  message: string
  stack: string
  url: string
  source: 'error' | 'unhandledrejection' | 'vue'
}

/** Per page load, so a render loop that throws every frame sends a handful, not thousands. */
export const MAX_REPORTS = 5

/** Errors that aren't Redlark's to fix: browser extensions, cross-origin scripts, a known Chrome quirk. */
export function isNoise(message: string, stack: string): boolean {
  if (!message && !stack) return true
  if (message === 'Script error.' || message === 'Script error') return true
  if (/ResizeObserver loop/.test(message)) return true
  if (/(chrome|moz|safari(-web)?)-extension:\/\//.test(stack)) return true
  return false
}

/** Turns whatever was thrown into a report, or null when it shouldn't be sent. */
export function toReport(err: unknown, source: ClientErrorReport['source'], url: string): ClientErrorReport | null {
  // The API's own errors (offline, wrong password, not allowed) are shown to the user already,
  // and server errors are reported by the server.
  if (err instanceof ApiError) return null
  let message = ''
  let stack = ''
  if (err instanceof Error) {
    message = `${err.name}: ${err.message}`
    stack = err.stack ?? ''
  } else if (typeof err === 'string') {
    message = err
  } else {
    try {
      message = JSON.stringify(err) ?? String(err)
    } catch {
      message = String(err)
    }
  }
  if (isNoise(message, stack)) return null
  return { message: message.slice(0, 500), stack: stack.slice(0, 4000), url: url.slice(0, 500), source }
}

/** A reporter that sends each distinct error once, and at most MAX_REPORTS a page load. */
export function createReporter(send: (report: ClientErrorReport) => void) {
  const seen = new Set<string>()
  return (report: ClientErrorReport | null) => {
    if (!report || seen.size >= MAX_REPORTS) return
    const key = `${report.message}\n${report.stack.split('\n')[1] ?? ''}`
    if (seen.has(key)) return
    seen.add(key)
    try {
      send(report)
    } catch {
      // Reporting must never cause an error of its own.
    }
  }
}

function post(report: ClientErrorReport) {
  void fetch('/api/client-errors', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(report),
    keepalive: true,
  }).catch(() => {})
}

/**
 * Watch for uncaught errors in the page and in Vue components. Call once, before mounting.
 * Returns a function for reporting an error that was caught but should still be sent.
 */
export function installErrorReporting(app: App, send: (report: ClientErrorReport) => void = post) {
  const sendOnce = createReporter(send)
  // While the page reloads for a new build (staleBuild.ts), the old page's errors aren't Redlark's to fix.
  const report = (r: ClientErrorReport | null) => {
    if (!isReloading()) sendOnce(r)
  }
  const here = () => window.location.pathname
  window.addEventListener('error', (e) => report(toReport(e.error ?? e.message, 'error', here())))
  window.addEventListener('unhandledrejection', (e) => report(toReport(e.reason, 'unhandledrejection', here())))
  app.config.errorHandler = (err, _instance, info) => {
    console.error(err) // Vue stops logging errors itself once a handler is set
    const r = toReport(err, 'vue', here())
    if (r) r.message = `${r.message} (${info})`.slice(0, 500)
    report(r)
  }
  return (err: unknown) => report(toReport(err, 'error', here()))
}
