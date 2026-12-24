import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../lib/api'
import {
  API_CACHE,
  FILES_CACHE,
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
import { localToday, pickOfflineSets } from '../lib/upcoming'
import { useAppStore } from './app'

const LS_USER = 'redlark.offline.user'
const LS_SAVED = 'redlark.offline.saved'
const LS_RECORDINGS = 'redlark.offline.recordings'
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
  files: number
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
 * Keeps the upcoming sets, their songs and sheet music on this device, so the installed app can
 * show them with no connection, and tracks whether the app is showing saved copies right now.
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

  /** Save the upcoming sets (and everything they need) on the device. */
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
        write(LS_USER, JSON.stringify(userId))
      }
      askToKeepStorage()
      const reads = await caches.open(API_CACHE)
      const files = await caches.open(FILES_CACHE)
      await saveRead<AppInfo>(reads, '/api/info')
      const libraries = await saveRead<LibraryInfo[]>(reads, '/api/libraries')
      const sets: SavedSet[] = []
      const wantedFiles = new Set<string>()
      let failed = 0
      for (const lib of libraries) {
        const base = `/api/libraries/${encodeURIComponent(lib.id)}`
        const [, summaries] = await Promise.all([
          saveRead<SongSummary[]>(reads, `${base}/songs`),
          saveRead<SetSummary[]>(reads, `${base}/sets`),
          saveRead(reads, `${base}/tags`).catch(() => null),
        ])
        const picked = pickOfflineSets(summaries, localToday())
        const songIds = new Set<string>()
        for (const s of picked) {
          const data = await saveRead<SongSetData>(reads, `${base}/sets/${encodeURIComponent(s.id)}`)
          const ids = data.items.map((i) => i.song_id).filter((id): id is string => !!id)
          ids.forEach((id) => songIds.add(id))
          sets.push({ id: s.id, name: s.name, libraryId: lib.id, libraryName: lib.name, songs: ids.length })
        }
        const songs: SongPayload[] = []
        failed += await inBatches([...songIds], 4, async (id) => {
          songs.push(await saveRead<SongPayload>(reads, `${base}/songs/${encodeURIComponent(id)}`))
        })
        for (const song of songs) {
          for (const a of song.attachments ?? []) {
            if (a.kind === 'pdf' || (a.kind === 'audio' && keepRecordings.value)) {
              wantedFiles.add(api.attachmentUrl(lib.id, a.id))
            }
          }
        }
      }
      failed += await inBatches([...wantedFiles], 2, (url) => saveFile(files, url))
      await pruneFiles(files, wantedFiles)
      saved.value = { at: new Date().toISOString(), sets, files: wantedFiles.size }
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
