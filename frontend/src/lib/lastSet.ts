// The saved set last open in the Set panel, kept on this device so a refresh (or reopening the app)
// brings it back. Only which set it was: the set itself is read from the server (or the device's
// offline copy) again. An unsaved set (lib/unsavedSet) wins over it, since that's newer work.
export const LS_LAST_SET = 'redlark.lastSet'

export interface LastSet {
  user: string | null // who opened it (null in the desktop app), so another sign-in doesn't see it
  setsLibrary: string // where the set lives: a library, or the organization's All libraries home
  setId: string
  library: string // the library open at the time (with All libraries, the one the songs list started from)
  shared: boolean // opened with "All libraries" picked
}

type Storage = Pick<globalThis.Storage, 'getItem' | 'setItem' | 'removeItem'>

function storage(): Storage | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage
  } catch {
    return null
  }
}

export function readLastSet(store: Storage | null = storage()): LastSet | null {
  try {
    const d = JSON.parse(store?.getItem(LS_LAST_SET) || 'null')
    if (!d || typeof d.setsLibrary !== 'string' || !d.setsLibrary || typeof d.setId !== 'string' || !d.setId) return null
    return {
      user: typeof d.user === 'string' ? d.user : null,
      setsLibrary: d.setsLibrary,
      setId: d.setId,
      library: typeof d.library === 'string' ? d.library : '',
      shared: d.shared === true,
    }
  } catch {
    return null
  }
}

export function writeLastSet(d: LastSet | null, store: Storage | null = storage()): void {
  try {
    if (d) store?.setItem(LS_LAST_SET, JSON.stringify(d))
    else store?.removeItem(LS_LAST_SET)
  } catch {
    /* private mode or full: the set just isn't reopened */
  }
}

/** The kept set, if it was this person's. */
export function lastSetFor(d: LastSet | null, user: string | null): LastSet | null {
  return d && (d.user ?? null) === (user ?? null) ? d : null
}

/** The library to open first for the kept set, if this person can still open it. */
export function libraryForLastSet(d: LastSet | null, user: string | null, libraries: { id: string }[]): string {
  const mine = lastSetFor(d, user)
  return mine && mine.library && libraries.some((l) => l.id === mine.library) ? mine.library : ''
}

/** Whether a failed reopen means the set is gone for good (deleted, or no longer this person's to
 * open), rather than just out of reach for now (offline, or the server is down). */
export function lastSetGone(status: number): boolean {
  return status === 401 || status === 403 || status === 404
}
