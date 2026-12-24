import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../lib/api'
import {
  API_CACHE,
  FILES_CACHE,
  FROM_DEVICE_HEADER,
  SOURCE_EVENT,
  askToKeepStorage,
  clearOfflineData,
  inBatches,
  offlineSupported,
  pruneFiles,
  registerServiceWorker,
  saveFile,
  saveRead,
  storageUse,
  unregisterServiceWorker,
  type StorageUse,
} from '../lib/offline'
import type { AppInfo, LibraryInfo, SetSummary, SongPayload, SongSetData, SongSummary } from '../lib/types'
import { useAppStore } from './app'

const LS_USER = 'redlark.offline.user'
const LS_SAVED = 'redlark.offline.saved'
const LS_RECORDINGS = 'redlark.offline.recordings'
const LS_LIBRARIES = 'redlark.offline.libraries'
// The newest sets kept on the device (with every song in the library).
const OFFLINE_SETS = 50
// Saving again when the app is opened or comes back online, at most this often.
const REFRESH_EVERY_MS = 10 * 60 * 1000

export interface SavedSet {
  id: string
  name: string
  libraryId: string
  libraryName: string
  songs: number
}

interface SavedState {
  at: string
  sets: SavedSet[]
  songs: number
  files: number
}

/** What was saved for one library, so a check that finds nothing changed (304) can skip the download. */
interface LibrarySaved {
  etag: string
  probe: string // one saved song's address, to tell whether the browser has since cleared the saved copies
  sets: SavedSet[]
  songs: number
  pdfs: string[] // sheet music of the songs in the saved sets
  recordings: string[]
}

const jsonAnswer = (data: unknown) => new Response(JSON.stringify(data), { headers: { 'content-type': 'application/json' } })

/**
 * Save every song in a library and its newest sets, from one download. Each song and set is
 * kept at its own address, where the service worker looks for it when there's no signal.
 */
async function saveLibrary(reads: Cache, lib: LibraryInfo, before: LibrarySaved | undefined): Promise<LibrarySaved> {
  const base = `/api/libraries/${encodeURIComponent(lib.id)}`
  const stillThere = before?.etag && (!before.probe || (await reads.match(before.probe)))
  const res = await fetch(`${base}/offline?sets=${OFFLINE_SETS}`, {
    credentials: 'same-origin',
    cache: 'no-store',
    headers: stillThere ? { 'if-none-match': before!.etag } : {},
  })
  if (res.headers.get(FROM_DEVICE_HEADER)) throw new Error('offline')
  if (res.status === 304 && before) return before
  if (!res.ok) throw new Error(`${base}/offline: ${res.status}`)
  const bundle = (await res.json()) as { sets: SongSetData[]; songs: SongPayload[] }

  const songUrl = (id: string) => `${base}/songs/${encodeURIComponent(id)}`
  const keep = new Set<string>()
  for (const song of bundle.songs) {
    keep.add(new URL(songUrl(song.id), location.origin).href)
    await reads.put(songUrl(song.id), jsonAnswer(song))
  }
  // Songs deleted since the last save.
  for (const req of await reads.keys()) {
    const path = new URL(req.url).pathname
    if (path.startsWith(`${base}/songs/`) && path.split('/').length === 6 && !keep.has(req.url)) await reads.delete(req)
  }
  const inSets = new Set<string>()
  const sets: SavedSet[] = []
  for (const set of bundle.sets) {
    await reads.put(`${base}/sets/${encodeURIComponent(set.id)}`, jsonAnswer(set))
    const ids = set.items.map((i) => i.song_id).filter((id): id is string => !!id)
    ids.forEach((id) => inSets.add(id))
    sets.push({ id: set.id, name: set.name, libraryId: lib.id, libraryName: lib.name, songs: ids.length })
  }
  const pdfs: string[] = []
  const recordings: string[] = []
  for (const song of bundle.songs) {
    if (!inSets.has(song.id)) continue
    for (const a of song.attachments ?? []) (a.kind === 'pdf' ? pdfs : recordings).push(api.attachmentUrl(lib.id, a.id))
  }
  return {
    etag: res.headers.get('etag') || '',
    probe: bundle.songs.length ? songUrl(bundle.songs[0].id) : '',
    sets,
    songs: bundle.songs.length,
    pdfs,
    recordings,
  }
}

function readJson<T>(key: string): T | null {
  try {
    const raw = localStorage.getItem(key)
    return raw ? (JSON.parse(raw) as T) : null
  } catch {
    return null
  }
}

function write(key: string, value: string | null): void {
  try {
    if (value === null) localStorage.removeItem(key)
    else localStorage.setItem(key, value)
  } catch {
    /* private mode */
  }
}

/**
 * Keeps every song and the 50 newest sets (with their sheet music) on this device, so the installed
 * app can show them with no connection, and tracks whether the app is showing saved copies right now.
 */
export const useOfflineStore = defineStore('offline', () => {
  const supported = offlineSupported
  const online = ref(typeof navigator === 'undefined' ? true : navigator.onLine)
  // The last answer from the API came from the device (no signal, or the server can't be reached).
  const fromDevice = ref(false)
  const saving = ref(false)
  const saved = ref<SavedState | null>(readJson<SavedState>(LS_SAVED))
  const keepRecordings = ref(readJson<boolean>(LS_RECORDINGS) === true)
  const storage = ref<StorageUse | null>(null)
  const lastError = ref('')
  let lastRun = 0
  let started = false

  const showingSaved = computed(() => !online.value || fromDevice.value)
  const savedSetIds = computed(() => new Set((saved.value?.sets ?? []).map((s) => `${s.libraryId}/${s.id}`)))

  function isSaved(libraryId: string, setId: string): boolean {
    return savedSetIds.value.has(`${libraryId}/${setId}`)
  }

  async function start() {
    const app = useAppStore()
    if (!supported || started) return
    started = true
    if (app.isLocal) {
      await unregisterServiceWorker().catch(() => {})
      return
    }
    window.addEventListener(SOURCE_EVENT, (e) => (fromDevice.value = (e as CustomEvent<boolean>).detail))
    window.addEventListener('online', () => {
      online.value = true
      refresh()
    })
    window.addEventListener('offline', () => (online.value = false))
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'visible') refresh()
    })
    try {
      await registerServiceWorker()
    } catch (e) {
      lastError.value = e instanceof Error ? e.message : String(e)
    }
    await refresh()
  }

  /** Save every song and the newest sets (with their sheet music) on the device. */
  async function refresh(force = false) {
    const app = useAppStore()
    const userId = app.user?.id
    if (!supported || app.isLocal || !userId || saving.value) return
    if (!navigator.onLine) return
    if (!force && Date.now() - lastRun < REFRESH_EVERY_MS) return
    lastRun = Date.now()
    saving.value = true
    lastError.value = ''
    try {
      // A different account on this device: start from nothing, so nobody sees another's library.
      if (readJson<string>(LS_USER) !== userId) {
        await clearOfflineData()
        saved.value = null
        write(LS_SAVED, null)
        write(LS_LIBRARIES, null)
        write(LS_USER, JSON.stringify(userId))
      }
      askToKeepStorage()
      const reads = await caches.open(API_CACHE)
      const files = await caches.open(FILES_CACHE)
      await saveRead<AppInfo>(reads, '/api/info')
      const libraries = await saveRead<LibraryInfo[]>(reads, '/api/libraries')
      const sets: SavedSet[] = []
      const wantedFiles = new Set<string>()
      const libInfo = readJson<Record<string, LibrarySaved>>(LS_LIBRARIES) ?? {}
      let songCount = 0
      let failed = 0
      for (const lib of libraries) {
        const base = `/api/libraries/${encodeURIComponent(lib.id)}`
        await Promise.all([
          saveRead<SongSummary[]>(reads, `${base}/songs`),
          saveRead<SetSummary[]>(reads, `${base}/sets`),
          saveRead(reads, `${base}/tags`).catch(() => null),
        ])
        const info = await saveLibrary(reads, lib, libInfo[lib.id])
        libInfo[lib.id] = info
        sets.push(...info.sets)
        songCount += info.songs
        info.pdfs.forEach((u) => wantedFiles.add(u))
        if (keepRecordings.value) info.recordings.forEach((u) => wantedFiles.add(u))
      }
      // Libraries this account can no longer open are forgotten.
      for (const id of Object.keys(libInfo)) if (!libraries.some((l) => l.id === id)) delete libInfo[id]
      write(LS_LIBRARIES, JSON.stringify(libInfo))
      failed += await inBatches([...wantedFiles], 2, (url) => saveFile(files, url))
      await pruneFiles(files, wantedFiles)
      saved.value = { at: new Date().toISOString(), sets, songs: songCount, files: wantedFiles.size }
      write(LS_SAVED, JSON.stringify(saved.value))
      if (failed) lastError.value = `${failed} item${failed === 1 ? '' : 's'} couldn't be saved. Redlark tries again later.`
    } catch {
      lastError.value = "Couldn't save the latest sets just now. Redlark tries again when it's back online."
    } finally {
      saving.value = false
      storage.value = await storageUse().catch(() => null)
    }
  }

  function setKeepRecordings(v: boolean) {
    keepRecordings.value = v
    write(LS_RECORDINGS, JSON.stringify(v))
    refresh(true)
  }

  async function clear() {
    await clearOfflineData()
    saved.value = null
    write(LS_SAVED, null)
    write(LS_LIBRARIES, null)
    write(LS_USER, null)
    lastRun = 0
    storage.value = await storageUse().catch(() => null)
  }

  async function loadStorage() {
    storage.value = await storageUse().catch(() => null)
  }

  return {
    supported, online, fromDevice, saving, saved, keepRecordings, storage, lastError, showingSaved,
    isSaved, start, refresh, setKeepRecordings, clear, loadStorage,
  }
})
