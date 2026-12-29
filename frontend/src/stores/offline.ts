import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api, type FolderChangesIn } from '../lib/api'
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
  FolderSaveStopped,
  FolderStore,
  folderAccess,
  folderSupported,
  forgetFolder,
  loadFolder,
  hashText,
  pickFolder,
  saveFolder,
  type DeviceStore,
  type FolderFile,
  type FolderState,
  type LibraryLayout,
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
// One save at a time across every Redlark window and tab on this device (they share the folder).
const SAVE_LOCK = 'redlark-save'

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

/** A change in the storage folder that waits on the user, shown on the Libraries page. */
export interface FolderQuestion {
  libraryId: string
  library: string
  path: string
  file: string // inside the library's folder, such as "Songs/Amazing Grace"
  kind: 'song' | 'set'
  /**
   * removed: the file was deleted from the folder. both: edited in the folder and in Redlark since the
   * last save. readonly: edited in a library this account can't change. unreadable: edited, but not
   * readable as a song or set.
   */
  why: 'removed' | 'both' | 'readonly' | 'unreadable'
  error?: string
}

/** What the user chose for a FolderQuestion, used on the next save. */
export type FolderChoice = 'folder' | 'redlark' | 'delete' | 'restore'

interface FolderSync {
  saved: LibrarySaved['folder']
  questions: FolderQuestion[]
  brought: number // songs and sets saved or deleted from the folder's changes
  notes: string[] // new files that couldn't be read
}

async function fetchFolder(lib: LibraryInfo, etag: string): Promise<Response> {
  const base = libraryBase(lib.id)
  const res = await fetch(`${base}/folder`, {
    credentials: 'same-origin',
    cache: 'no-store',
    headers: etag ? { 'if-none-match': etag } : {},
  })
  if (res.headers.get(FROM_DEVICE_HEADER)) throw new Error('offline')
  if (!res.ok && res.status !== 304) throw new Error(`${base}/folder: ${res.status}`)
  return res
}

/**
 * Keep a library's folder and Redlark in step. First, edits made to its song and set files outside
 * Redlark, and new files in Songs or Sets, are sent to the server as if they were made in the app.
 * A file deleted from the folder, or changed both there and in Redlark, waits on the user (``choices``
 * holds their answers). Then every song and set is written as an OpenSong file, leaving alone the
 * files that wait, and each song file is given its place in Attachments. Skips the download when
 * nothing changed on either side since the last time.
 */
async function syncLibraryFolder(
  folder: FolderStore,
  lib: LibraryInfo,
  library: string,
  name: string,
  before: LibrarySaved['folder'],
  canEdit: boolean,
  choices: Map<string, FolderChoice>,
): Promise<FolderSync> {
  const changes = await folder.scan(lib.id)
  const changed = changes.edited.length + changes.added.length + changes.removed.length > 0
  const same = before?.name === name && folder.index.libraries[lib.id]?.folder === name
  let res = await fetchFolder(lib, same && !changed ? (before?.etag ?? '') : '')
  if (res.status === 304 && before) return { saved: before, questions: [], brought: 0, notes: [] }
  let bundle = (await res.json()) as FolderBundle

  // What the server has now, by id, to tell whether Redlark changed a file since it was written.
  const serverHash = new Map<string, string>()
  for (const f of [...bundle.songs, ...bundle.sets]) serverHash.set(f.id, hashText(f.text))
  // A file that already holds what the server has isn't a change made in the folder: Redlark wrote it
  // in a save that was cut short before the index noted it.
  const serverFiles = new Map([...bundle.songs, ...bundle.sets].map((f) => [`${name}/${f.file}`, hashText(f.text)]))
  changes.added = changes.added.filter((f) => serverFiles.get(f.path) !== hashText(f.text))
  changes.edited = changes.edited.filter((f) => !(f.id && serverHash.get(f.id) === hashText(f.text)))
  const questions: FolderQuestion[] = []
  const hold = new Set<string>()
  const send: FolderChangesIn = { songs: [], sets: [], delete_songs: [], delete_sets: [] }
  const sentPaths = new Map<string, FolderFile>()
  const ask = (f: Omit<FolderFile, 'text'>, why: FolderQuestion['why'], error?: string) => {
    questions.push({ libraryId: lib.id, library, path: f.path, file: f.file, kind: f.kind, why, error })
    hold.add(f.path)
  }
  const queue = (f: FolderFile, id?: string) => {
    ;(f.kind === 'set' ? send.sets : send.songs).push({ file: f.file, text: f.text, id })
    sentPaths.set(f.file, f)
    hold.add(f.path)
  }

  for (const f of changes.edited) {
    const choice = choices.get(f.path)
    if (choice === 'redlark') {
      folder.rewrite(lib.id, f.path)
      continue
    }
    if (!canEdit) {
      ask(f, 'readonly')
      continue
    }
    const now = f.id ? serverHash.get(f.id) : undefined
    // Deleted in Redlark meanwhile: the folder's edit comes back as a new song or set.
    if (f.id && now === undefined) queue(f)
    else if (now !== undefined && now !== f.hash && choice !== 'folder') ask(f, 'both')
    else queue(f, f.id)
  }
  if (canEdit) for (const f of changes.added) queue(f)
  for (const f of changes.removed) {
    const choice = choices.get(f.path)
    if (!canEdit || choice === 'restore' || !f.id || !serverHash.has(f.id)) {
      folder.rewrite(lib.id, f.path)
      continue
    }
    if (choice === 'delete') (f.kind === 'set' ? send.delete_sets : send.delete_songs).push(f.id)
    else ask(f, 'removed')
  }

  let brought = 0
  const notes: string[] = []
  if (sentPaths.size || send.delete_songs.length || send.delete_sets.length) {
    const out = await api.folderChanges(lib.id, send)
    brought = out.saved.length + out.deleted
    for (const e of out.errors) {
      const f = sentPaths.get(e.file)
      if (!f) continue
      if (changes.added.includes(f)) {
        folder.skip(f.path, f.text)
        notes.push(`${library}/${f.file}: ${e.error}`)
      } else ask(f, 'unreadable', e.error)
    }
    for (const s of out.saved) hold.delete(sentPaths.get(s.file)?.path ?? '')
    res = await fetchFolder(lib, '')
    bundle = (await res.json()) as FolderBundle
  }
  await folder.writeTexts(lib.id, name, [...bundle.songs, ...bundle.sets], hold)
  // A new file brought in under another name (a ChordPro file, say) is replaced by Redlark's own file.
  const written = new Set([...bundle.songs, ...bundle.sets].map((f) => `${name}/${f.file}`))
  for (const f of changes.added) {
    if (!hold.has(f.path) && !written.has(f.path) && !folder.index.skipped?.[f.path]) await folder.removeAdded(f.path)
  }
  for (const a of bundle.attachments) folder.place(api.attachmentUrl(lib.id, a.id), `${name}/${a.file}`)
  // A song file saved before under another name (the song or library was renamed) goes to its new name.
  for (const a of bundle.attachments) {
    const url = api.attachmentUrl(lib.id, a.id)
    const saved = folder.index.answers[url]
    if (saved && saved.path !== `${name}/${a.file}`) await folder.delete(url)
  }
  return { saved: { name, etag: res.headers.get('etag') || '' }, questions, brought, notes }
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
  // Changes in the folder that wait on the user, and what they chose (used on the next save).
  const folderQuestions = ref<FolderQuestion[]>([])
  const folderChoices = new Map<string, FolderChoice>()
  // How far the save under way has got, for the Libraries page.
  const progress = ref('')
  let savingName = ''
  let running: Promise<void> | null = null
  let stopping = false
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
    progress.value = ''
    running = withSaveLock(() => save(userId))
    try {
      await running
    } finally {
      running = null
      stopping = false
      saving.value = false
      progress.value = ''
      storage.value = await storageUse().catch(() => null)
    }
  }

  /**
   * Run a save while holding the device-wide save lock, so two Redlark windows never save into the
   * same folder at once. When another window is saving, this one leaves it to that one.
   */
  async function withSaveLock(run: () => Promise<void>): Promise<void> {
    const locks = typeof navigator !== 'undefined' ? navigator.locks : undefined
    if (!locks) return run()
    await locks.request(SAVE_LOCK, { ifAvailable: true }, async (lock) => {
      if (!lock) {
        lastRun = 0 // try again next time the app is opened
        return
      }
      await run()
    })
  }

  /** Stop the save under way, if any, at the next file (what's written so far is kept). */
  async function stopSaving() {
    if (!running) return
    stopping = true
    await running.catch(() => undefined)
  }

  async function save(userId: string) {
    const app = useAppStore()
    let folder: FolderStore | null | 'blocked' = null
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
      folder = await openFolder(userId)
      if (folder === 'blocked') return
      if (folder) {
        folder.shouldStop = () => stopping
        folder.onProgress = (done, total) => {
          if (total) progress.value = `Saving ${savingName} into the folder: ${done} of ${total} songs and sets`
        }
      }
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
      const questions: FolderQuestion[] = []
      const notes: string[] = []
      let brought = 0
      // The user's answers are used once, by this save.
      const choices = new Map(folderChoices)
      folderChoices.clear()
      const folderLibraries = [
        ...libraries,
        ...libraries
          .filter((l) => l.shared_sets_id)
          .map((l) => ({ id: l.shared_sets_id!, name: l.org_name ? `${l.org_name} - All libraries` : 'All libraries' })),
      ].filter((l, i, all) => all.findIndex((x) => x.id === l.id) === i)
      // A folder left by a save that was cut short before Redlark noted it, holding only this library's
      // files as the server has them, is this library's folder (not the user's own, to keep out of).
      const ours = async (id: string, name: string) => {
        const lib = folderLibraries.find((l) => l.id === id)
        if (!lib || !(folder instanceof FolderStore)) return false
        const layout = (await (await fetchFolder(lib as LibraryInfo, '')).json()) as LibraryLayout
        return folder.onlyHolds(name, layout)
      }
      const folderNames = folder ? await folder.folderNames(folderLibraries, ours) : {}
      for (const lib of libraries) {
        if (stopping) throw new FolderSaveStopped()
        const mode = libraryMode(lib.id)
        if (mode === 'off') {
          await forgetLibrary(reads, lib.id)
          if (folder) await folder.forgetTexts(lib.id)
          delete libInfo[lib.id]
          continue
        }
        const base = libraryBase(lib.id)
        savingName = lib.name
        if (folder) progress.value = `Saving ${lib.name} into the folder`
        // The folder's own changes first, so what's saved next already has them.
        let folderSaved: LibrarySaved['folder']
        if (folder) {
          const sync = await syncLibraryFolder(
            folder, lib, lib.name, folderNames[lib.id], libInfo[lib.id]?.folder, lib.role !== 'viewer', choices,
          )
          folderSaved = sync.saved
          questions.push(...sync.questions)
          brought += sync.brought
          notes.push(...sync.notes)
        }
        await Promise.all([
          saveRead<SongSummary[]>(reads, `${base}/songs`),
          saveRead<SetSummary[]>(reads, `${base}/sets`),
          saveRead(reads, `${base}/tags`).catch(() => null),
        ])
        const info = await saveLibrary(reads, lib, libInfo[lib.id])
        if (folderSaved) info.folder = folderSaved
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
        if (stopping) throw new FolderSaveStopped()
        savingName = folderNames[id] ?? 'All libraries'
        await saveRead<SetSummary[]>(reads, `${libraryBase(id)}/sets`)
        const lib = { id, name: 'All libraries' } as LibraryInfo
        let folderSaved: LibrarySaved['folder']
        if (folder) {
          // Sets made with "All libraries" point at songs in several libraries: they're only written here.
          const sync = await syncLibraryFolder(folder, lib, folderNames[id], folderNames[id], libInfo[id]?.folder, false, choices)
          folderSaved = sync.saved
          questions.push(...sync.questions)
        }
        const info = await saveLibrary(reads, lib, libInfo[id])
        if (folderSaved) info.folder = folderSaved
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
      if (folder && wantedFiles.size) progress.value = 'Saving sheet music and recordings into the folder'
      failed += await inBatches([...wantedFiles], 2, async (url) => {
        if (stopping) throw new FolderSaveStopped()
        await saveFile(files, url)
      })
      if (stopping) throw new FolderSaveStopped()
      await pruneFiles(files, wantedFiles)
      if (folder) {
        await folder.save()
        // Kept in the folder now, so the browser doesn't hold a second copy.
        await clearBrowserCopies()
        folderQuestions.value = questions
        if (brought) {
          app.notify(`Saved ${brought} ${brought === 1 ? 'change' : 'changes'} from the folder ${folderName.value}`)
          await app.loadSongs()
        }
        if (notes.length) lastError.value = `Redlark couldn't read ${notes.join('; ')}`
      } else folderQuestions.value = []
      saved.value = { at: new Date().toISOString(), libraries: saves, files: wantedFiles.size }
      write(LS_SAVED, JSON.stringify(saved.value))
      if (failed) lastError.value = `${failed} item${failed === 1 ? '' : 's'} couldn't be saved. Redlark tries again later.`
    } catch (e) {
      if (e instanceof FolderSaveStopped || stopping) return
      lastError.value =
        folderState.value === 'ready'
          ? `Couldn't save the latest songs and sets into the folder ${folderName.value} just now. Redlark tries again later.`
          : "Couldn't save the latest songs and sets just now. Redlark tries again when it's back online."
    } finally {
      // What was written so far stays known to Redlark, so the next save carries on from there.
      if (folder instanceof FolderStore) await folder.save().catch(() => undefined)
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
    await stopSaving()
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
    if (folderState.value !== 'ready') return
    await stopSaving()
    await refresh(true)
  }

  /** The user's answer to a change in the folder that waits on them; saves again to use it. */
  async function answerFolder(q: FolderQuestion, choice: FolderChoice) {
    folderChoices.set(q.path, choice)
    folderQuestions.value = folderQuestions.value.filter((x) => x.path !== q.path)
    await refresh(true)
  }

  /** Back to the browser's own storage. The folder and its files stay as they are. */
  async function useBrowserStorage() {
    await stopSaving()
    await forgetFolder()
    folderName.value = ''
    folderState.value = 'none'
    await refresh(true)
  }

  async function clear() {
    await stopSaving()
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
    supported, online, fromDevice, saving, progress, saved, storage, lastError, showingSaved, folderName, folderState,
    folderQuestions, answerFolder,
    libraryMode, setLibraryMode, start, refresh, clear, loadStorage,
    checkFolder, chooseFolder, allowFolder, useBrowserStorage,
  }
})
