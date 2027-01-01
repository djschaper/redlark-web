/**
 * Recovers a tab that was left open while Redlark was updated on the server.
 *
 * Each build names its scripts and styles by their contents (LoginView-D1pKq9Sn.css), and the
 * server only has the newest build's files. A tab still running the old build asks for old names
 * the first time it opens a page it hasn't loaded yet, and gets "Unable to preload CSS" or "Failed
 * to fetch dynamically imported module". Loading the page again picks up the new build, so Redlark
 * does that by itself, once, and doesn't report the error.
 *
 * Pages are loaded lazily by the router in main.ts. A lazy import() anywhere else is covered too,
 * through Vite's vite:preloadError event.
 */
import type { Router } from 'vue-router'

/** Set once a reload has started, so errors from the old page on its way out aren't reported. */
let reloading = false

export function isReloading(): boolean {
  return reloading
}

/** The messages browsers and Vite give when a build's script or style file can't be loaded. */
const MISSING_FILE = [
  /Unable to preload CSS/i, // Vite
  /Failed to fetch dynamically imported module/i, // Chrome, Edge
  /error loading dynamically imported module/i, // Firefox
  /Importing a module script failed/i, // Safari
]

export function isStaleBuildError(err: unknown): boolean {
  const message = err instanceof Error ? err.message : typeof err === 'string' ? err : ''
  return MISSING_FILE.some((re) => re.test(message))
}

/** When the last automatic reload happened, kept for the tab (sessionStorage). */
export const RELOAD_KEY = 'redlark-stale-build-reload'

/**
 * A reload that fails the same way again within this long means the file is really missing (or
 * the server is mid-update), so the error is left to show and be reported instead of looping.
 */
export const RELOAD_GUARD_MS = 30_000

export interface ReloadDeps {
  now: number
  online: boolean
  storage: Pick<Storage, 'getItem' | 'setItem'> | null
}

/** Whether to reload now, and if so, notes the time so the next failure doesn't reload again. */
export function shouldReload({ now, online, storage }: ReloadDeps): boolean {
  // Offline, a reload could land on the browser's "no connection" page instead of the saved app.
  if (!online) return false
  let last = NaN
  try {
    last = Number(storage?.getItem(RELOAD_KEY))
  } catch {
    // Storage can be off (private windows, blocked cookies): reload once, as if it were empty.
  }
  if (Number.isFinite(last) && now - last >= 0 && now - last < RELOAD_GUARD_MS) return false
  try {
    storage?.setItem(RELOAD_KEY, String(now))
  } catch {
    // As above: without storage a second failure can't be noticed, but the server sends the
    // page itself uncached (no-cache), so the reload gets the new build.
  }
  return true
}

function sessionStore(): Storage | null {
  try {
    return window.sessionStorage
  } catch {
    return null
  }
}

/**
 * Loads the page again, at `path` when given (the page the user was opening), if the guard allows.
 * Returns whether it did.
 */
export function reloadForNewBuild(path?: string): boolean {
  if (reloading) return true
  if (!shouldReload({ now: Date.now(), online: navigator.onLine !== false, storage: sessionStore() })) return false
  reloading = true
  if (path && path !== window.location.pathname + window.location.search + window.location.hash) {
    window.location.assign(path)
  } else {
    window.location.reload()
  }
  return true
}

/** Where the router is headed, so a failed page load can reload straight into that page. */
let headedTo: string | undefined

/**
 * Watch for an old build's missing files. Call once, before mounting. `report` is used when the
 * guard stops a second reload, so a file that's really missing still reaches the error reports.
 */
export function installStaleBuildRecovery(router: Router, report: (err: unknown) => void) {
  router.beforeEach((to) => {
    headedTo = to.fullPath
  })
  router.afterEach(() => {
    headedTo = undefined
  })
  window.addEventListener('vite:preloadError', (event) => {
    // preventDefault stops Vite throwing the error; the page is going away anyway.
    if (reloadForNewBuild(headedTo)) event.preventDefault()
  })
  // Backstop for a failed import() that didn't come through Vite's preload helper.
  router.onError((err, to) => {
    if (isReloading()) return
    if (!isStaleBuildError(err)) {
      // The router stops logging navigation errors itself once a handler is set.
      console.error(err)
      return
    }
    if (!reloadForNewBuild(to.fullPath)) report(err)
  })
}
