// The welcome above the song list of a new organization's first library. Sign-up gives that library
// a sample song (backend redlark/welcome.py); while it's the only song there, the list shows a short
// welcome with a pointer to Import. It goes once the library has other songs or the sample is gone,
// or when it's closed (remembered on this device, per library).

// Keep in step with WELCOME_SONG_UUID in backend/redlark/welcome.py.
export const WELCOME_SONG_UUID = '0d6e1c0b-5a3b-4e1f-8b8e-77656c636f6d'
export const LS_WELCOME_CLOSED = 'redlark.welcomeClosed'

type Storage = Pick<globalThis.Storage, 'getItem' | 'setItem'>

function storage(): Storage | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage
  } catch {
    return null
  }
}

/** Libraries whose welcome was closed on this device. */
export function closedWelcomes(store: Storage | null = storage()): string[] {
  try {
    const ids = JSON.parse(store?.getItem(LS_WELCOME_CLOSED) || '[]')
    return Array.isArray(ids) ? ids.filter((id): id is string => typeof id === 'string') : []
  } catch {
    return []
  }
}

export function closeWelcome(libraryId: string, store: Storage | null = storage()): void {
  const ids = closedWelcomes(store).filter((id) => id !== libraryId)
  ids.push(libraryId)
  try {
    store?.setItem(LS_WELCOME_CLOSED, JSON.stringify(ids.slice(-50)))
  } catch {
    // Private browsing or a full disk: it just shows again next time.
  }
}

/** Whether a library's songs are only the sample song, so the welcome is worth showing. */
export function onlySample(songs: { uuid: string }[]): boolean {
  return songs.length > 0 && songs.every((s) => s.uuid === WELCOME_SONG_UUID)
}

export function showWelcome(libraryId: string | null | undefined, songs: { uuid: string }[], closed: string[]): boolean {
  return !!libraryId && !closed.includes(libraryId) && onlySample(songs)
}
