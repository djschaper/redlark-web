import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../lib/api'
import {
  API_CACHE,
  FILES_CACHE,
  FROM_DEVICE_HEADER,
  SOURCE_EVENT,
  askToKeepStorage,
  clearBrowserCopies,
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
import {
  FolderStore,
  folderAccess,
  folderSupported,
  forgetFolder,
  libraryFolderNames,
  loadFolder,
  pickFolder,
  saveFolder,
  type DeviceStore,
  type FolderState,
} from '../lib/folder'
import type { AppInfo, LibraryInfo, SetSummary, SongPayload, SongSetData, SongSummary } from '../lib/types'
import { useAppStore } from './app'

const LS_USER = 'redlark.offline.user'
const LS_SAVED = 'redlark.offline.saved'
const LS_LIBRARIES = 'redlark.offline.libraries'
// What this device keeps of each library (library id -> mode). Libraries not listed get the default.
const LS_MODES = 'redlark.offline.modes'
// Where the last save went ("browser" or "folder"), so a switch saves everything again.
const LS_TARGET = 'redlark.offline.target'

/** What a device keeps of a library: nothing, songs and sets with sheet music, or recordings too. */
export type OfflineMode = 'off' | 'sheets' | 'all'
const OFFLINE_MODES: OfflineMode[] = ['off', 'sheets', 'all']
export const DEFAULT_OFFLINE_MODE: OfflineMode = 'sheets'
// Saving again when the app is opened or comes back online, at most this often.
const REFRESH_EVERY_MS = 10 * 60 * 1000

/** One library as saved on this device, for Settings. */
export interface SavedLibrary {
  id: string
  name: string
  songs: number
  sets: number
  files: number
}

interface SavedState {
  at: string
  libraries: SavedLibrary[]
  files: number
}

/** What was saved for one library, so a check that finds nothing changed (304) can skip the download. */
interface LibrarySaved {
  etag: string
  probe: string // one saved song's address, to tell whether the browser has since cleared the saved copies
  songs: number
  sets: number
  pdfs: string[] // sheet music of every song
  recordings: string[]
  folder?: { name: string; etag: string } // in the storage folder: its folder and its files' version
}

/** The library as OpenSong files, from the server (GET .../folder). */
interface FolderBundle {
  songs: { id: string; file: string; text: string }[]
  sets: { id: string; file: string; text: string }[]
  attachments: { id: string; song_id: string; kind: string; file: string }[]
}

const jsonAnswer = (data: unknown) => new Response(JSON.stringify(data), { headers: { 'content-type': 'application/json' } })
const libraryBase = (id: string) => `/api/libraries/${encodeURIComponent(id)}`

/** True for a saved song or set of this library (not its lists, which stay for browsing). */
function isLibraryItem(url: string, base: string): boolean {
  const path = new URL(url).pathname
  return (path.startsWith(`${base}/songs/`) || path.startsWith(`${base}/sets/`)) && path.split('/').length === 6
}

/**
 * Save every song and set in a library, from one download. Each one is kept at its own address,
 * where the service worker looks for it when there's no signal.
 */
async function saveLibrary(reads: DeviceStore, lib: LibraryInfo, before: LibrarySaved | undefined): Promise<LibrarySaved> {
  const base = libraryBase(lib.id)
  const stillThere = before?.etag && (!before.probe || (await reads.match(before.probe)))
  const res = await fetch(`${base}/offline`, {
    credentials: 'same-origin',
    cache: 'no-store',
    headers: stillThere ? { 'if-none-match': before!.etag } : {},
  })
  if (res.headers.get(FROM_DEVICE_HEADER)) throw new Error('offline')
  if (res.status === 304 && before) return before
  if (!res.ok) throw new Error(`${base}/offline: ${res.status}`)
  const bundle = (await res.json()) as { sets: SongSetData[]; songs: SongPayload[] }

  const keep = new Set<string>()
  const put = async (url: string, data: unknown) => {
    keep.add(new URL(url, location.origin).href)
    await reads.put(url, jsonAnswer(data))
  }
  for (const song of bundle.songs) await put(`${base}/songs/${encodeURIComponent(song.id)}`, song)
  for (const set of bundle.sets) await put(`${base}/sets/${encodeURIComponent(set.id)}`, set)
  // Songs and sets deleted since the last save.
  for (const req of await reads.keys()) if (isLibraryItem(req.url, base) && !keep.has(req.url)) await reads.delete(req)

  const pdfs: string[] = []
  const recordings: string[] = []
  for (const song of bundle.songs) {
    for (const a of song.attachments ?? []) (a.kind === 'pdf' ? pdfs : recordings).push(api.attachmentUrl(lib.id, a.id))
  }
  return {
    etag: res.headers.get('etag') || '',
    probe: bundle.songs.length ? `${base}/songs/${encodeURIComponent(bundle.songs[0].id)}` : '',
    songs: bundle.songs.length,
    sets: bundle.sets.length,
    pdfs,
    recordings,
  }
}

/** Remove a library's saved songs and sets (its PDFs go with the next prune). */
async function forgetLibrary(reads: DeviceStore, id: string): Promise<void> {
  const base = libraryBase(id)
  for (const req of await reads.keys()) if (isLibraryItem(req.url, base)) await reads.delete(req)
}

/**
 * Write a library's songs and sets into its folder as OpenSong files, and say where each of its song
 * files goes. Skips the download when nothing changed since the last time (same folder, same files).
 */
async function saveLibraryFiles(
  folder: FolderStore,
  lib: LibraryInfo,
  name: string,
  before: LibrarySaved['folder'],
): Promise<LibrarySaved['folder']> {
  const base = libraryBase(lib.id)
  const same = before?.name === name && folder.index.libraries[lib.id]?.folder === name
  const res = await fetch(`${base}/folder`, {
    credentials: 'same-origin',
    cache: 'no-store',
    headers: same && before?.etag ? { 'if-none-match': before.etag } : {},
  })
  if (res.headers.get(FROM_DEVICE_HEADER)) throw new Error('offline')
  if (res.status === 304 && before) return before
  if (!res.ok) throw new Error(`${base}/folder: ${res.status}`)
  const bundle = (await res.json()) as FolderBundle
  await folder.writeTexts(lib.id, name, [...bundle.songs, ...bundle.sets])
  for (const a of bundle.attachments) folder.place(api.attachmentUrl(lib.id, a.id), `${name}/${a.file}`)
  // A song file saved before under another name (the song or library was renamed) goes to its new name.
  for (const a of bundle.attachments) {
    const url = api.attachmentUrl(lib.id, a.id)
    const saved = folder.index.answers[url]
    if (saved && saved.path !== `${name}/${a.file}`) await folder.delete(url)
  }
  return { name, etag: res.headers.get('etag') || '' }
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
 * Keeps whole libraries (every song, set and sheet music PDF) on this device, so the installed app
 * can show them with no connection, and tracks whether the app is showing saved copies right now.
 * Each library can be set, per device, to keep nothing, songs and sheet music, or recordings too.
 */
export const useOfflineStore = defineStore('offline', () => {
  const supported = offlineSupported
  const online = ref(typeof navigator === 'undefined' ? true : navigator.onLine)
  // The last answer from the API came from the device (no signal, or the server can't be reached).
  const fromDevice = ref(false)
  const saving = ref(false)
  const stored = readJson<SavedState>(LS_SAVED)
  const saved = ref<SavedState | null>(stored && Array.isArray(stored.libraries) ? stored : null)
  const modes = ref<Record<string, OfflineMode>>(readJson<Record<string, OfflineMode>>(LS_MODES) ?? {})
  const storage = ref<StorageUse | null>(null)
  const lastError = ref('')
  // The storage folder: a folder the user picked, where songs, sets and files are kept as files.
  const folderName = ref('')
  const folderState = ref<FolderState>('none')
  let lastRun = 0
  let started = false

  const showingSaved = computed(() => !online.value || fromDevice.value)

  /** What this device keeps of a library. */
  function libraryMode(id: string): OfflineMode {
    const m = modes.value[id]
    return m && OFFLINE_MODES.includes(m) ? m : DEFAULT_OFFLINE_MODE
  }

  function setLibraryMode(id: string, mode: OfflineMode) {
    modes.value = { ...modes.value, [id]: mode }
    write(LS_MODES, JSON.stringify(modes.value))
    refresh(true)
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

  /** Save each library this device keeps offline: every song, set and sheet music PDF. */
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
      // The storage folder, when one is picked and Redlark may use it; else the browser's own storage.
      const folder = await openFolder(userId)
      if (folder === 'blocked') return
      const target = folder ? 'folder' : 'browser'
      let libInfo = readJson<Record<string, LibrarySaved>>(LS_LIBRARIES) ?? {}
      if (readJson<string>(LS_TARGET) !== target) libInfo = {}
      askToKeepStorage()
      const lists = await caches.open(API_CACHE)
      // The account and the list of libraries always stay in the browser, so the app opens with no signal
      // and can ask for the folder again; songs, sets and their files go into the folder when there is one.
      const reads: DeviceStore = folder ?? lists
      const files: DeviceStore = folder ?? (await caches.open(FILES_CACHE))
      await saveRead<AppInfo>(lists, '/api/info')
      const libraries = await saveRead<LibraryInfo[]>(lists, '/api/libraries')
      const saves: SavedLibrary[] = []
      const wantedFiles = new Set<string>()
      let failed = 0
      const folderNames = libraryFolderNames(
        [
          ...libraries,
          ...libraries
            .filter((l) => l.shared_sets_id)
            .map((l) => ({ id: l.shared_sets_id!, name: l.org_name ? `${l.org_name} - All libraries` : 'All libraries' })),
        ].filter((l, i, all) => all.findIndex((x) => x.id === l.id) === i),
      )
      for (const lib of libraries) {
        const mode = libraryMode(lib.id)
        if (mode === 'off') {
          await forgetLibrary(reads, lib.id)
          if (folder) await folder.forgetTexts(lib.id)
          delete libInfo[lib.id]
          continue
        }
        const base = libraryBase(lib.id)
        await Promise.all([
          saveRead<SongSummary[]>(reads, `${base}/songs`),
          saveRead<SetSummary[]>(reads, `${base}/sets`),
          saveRead(reads, `${base}/tags`).catch(() => null),
        ])
        const info = await saveLibrary(reads, lib, libInfo[lib.id])
        if (folder) info.folder = await saveLibraryFiles(folder, lib, folderNames[lib.id], libInfo[lib.id]?.folder)
        libInfo[lib.id] = info
        const files = [...info.pdfs, ...(mode === 'all' ? info.recordings : [])]
        files.forEach((u) => wantedFiles.add(u))
        saves.push({ id: lib.id, name: lib.name, songs: info.songs, sets: info.sets, files: files.length })
      }
      // Each organization's sets made with "All libraries" (their songs are saved with their libraries),
      // when any of its libraries is kept on this device.
      const shared = new Set(
        libraries.filter((l) => l.shared_sets_id && libraryMode(l.id) !== 'off').map((l) => l.shared_sets_id!),
      )
      for (const id of shared) {
        await saveRead<SetSummary[]>(reads, `${libraryBase(id)}/sets`)
        const lib = { id, name: 'All libraries' } as LibraryInfo
        const info = await saveLibrary(reads, lib, libInfo[id])
        if (folder) info.folder = await saveLibraryFiles(folder, lib, folderNames[id], libInfo[id]?.folder)
        libInfo[id] = info
      }
      // Libraries this account can no longer open are forgotten.
      const known = (id: string) => libraries.some((l) => l.id === id) || shared.has(id)
      for (const id of Object.keys(libInfo)) {
        if (!known(id)) {
          await forgetLibrary(reads, id)
          delete libInfo[id]
        }
      }
      if (folder) for (const id of folder.libraryIds()) if (!known(id) || !libInfo[id]) await folder.forgetTexts(id)
      write(LS_LIBRARIES, JSON.stringify(libInfo))
      write(LS_TARGET, JSON.stringify(target))
      failed += await inBatches([...wantedFiles], 2, (url) => saveFile(files, url))
      await pruneFiles(files, wantedFiles)
      if (folder) {
        await folder.save()
        // Kept in the folder now, so the browser doesn't hold a second copy.
        await clearBrowserCopies()
      }
      saved.value = { at: new Date().toISOString(), libraries: saves, files: wantedFiles.size }
      write(LS_SAVED, JSON.stringify(saved.value))
      if (failed) lastError.value = `${failed} item${failed === 1 ? '' : 's'} couldn't be saved. Redlark tries again later.`
    } catch {
      lastError.value =
        folderState.value === 'ready'
          ? `Couldn't save the latest songs and sets into the folder ${folderName.value} just now. Redlark tries again later.`
          : "Couldn't save the latest songs and sets just now. Redlark tries again when it's back online."
    } finally {
      saving.value = false
      storage.value = await storageUse().catch(() => null)
    }
  }

  /**
   * The storage folder to save into: null for the browser's own storage, or "blocked" when a folder
   * is picked but Redlark can't use it now (it waits for the user's OK, or the folder is gone). Songs
   * then aren't saved anywhere else, so they don't quietly end up back in the browser.
   */
  async function openFolder(userId: string): Promise<FolderStore | null | 'blocked'> {
    let choice = await loadFolder()
    if (choice && choice.userId !== userId) {
      await forgetFolder() // another account's folder
      choice = null
    }
    folderName.value = choice?.handle.name ?? ''
    if (!choice) {
      folderState.value = 'none'
      return null
    }
    folderState.value = await folderAccess(choice.handle).catch(() => 'missing' as const)
    if (folderState.value !== 'ready') return 'blocked'
    return FolderStore.open(choice.handle, userId)
  }

  /** What the Libraries page shows about the storage folder, without saving anything. */
  async function checkFolder() {
    const app = useAppStore()
    if (!folderSupported || app.isLocal || !app.user) return
    const choice = await loadFolder()
    folderName.value = choice && choice.userId === app.user.id ? choice.handle.name : ''
    folderState.value = folderName.value ? await folderAccess(choice!.handle).catch(() => 'missing' as const) : 'none'
  }

  /** Pick a folder for Redlark's songs, sets and files, and save them into it. */
  async function chooseFolder() {
    const app = useAppStore()
    if (!app.user) return
    const handle = await pickFolder()
    if (!handle) return
    await saveFolder({ handle, userId: app.user.id })
    folderName.value = handle.name
    folderState.value = 'ready'
    await refresh(true)
  }

  /** The user's OK to open the folder again (follows their tap). */
  async function allowFolder() {
    const choice = await loadFolder()
    if (!choice) return
    folderState.value = await folderAccess(choice.handle, true).catch(() => 'missing' as const)
    if (folderState.value === 'ready') await refresh(true)
  }

  /** Back to the browser's own storage. The folder and its files stay as they are. */
  async function useBrowserStorage() {
    await forgetFolder()
    folderName.value = ''
    folderState.value = 'none'
    await refresh(true)
  }

  async function clear() {
    await clearOfflineData()
    // On sign out, this device stops using the folder (its files stay there).
    await forgetFolder()
    folderName.value = ''
    folderState.value = 'none'
    write(LS_TARGET, null)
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
    supported, online, fromDevice, saving, saved, storage, lastError, showingSaved, folderName, folderState,
    libraryMode, setLibraryMode, start, refresh, clear, loadStorage,
    checkFolder, chooseFolder, allowFolder, useBrowserStorage,
  }
})
