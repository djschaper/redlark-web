// The storage folder: a folder the user picks (Chrome, Edge, Opera and Samsung Internet, on a computer
// or Android), where the installed app keeps each library's songs, sets and files as ordinary files,
// in place of the browser's own storage, which can't be opened as a folder.
//
// The folder holds one folder per library, laid out like an OpenSong folder library:
//   <Library>/Songs/<title>                    OpenSong song files
//   <Library>/Sets/<name>                      OpenSong set files
//   <Library>/Attachments/<song>/<file>        sheet music PDFs and recordings
//   .redlark/                                  what the app itself reads with no signal (index.json
//                                              and the server's answers, as JSON)
//
// The service worker (pwa/sw.js) reads the same folder when there's no signal: keep FOLDER_DB,
// FOLDER_STORE, FOLDER_KEY, META_FOLDER, INDEX_FILE and the index format in step with it.

export const FOLDER_DB = 'redlark'
export const FOLDER_STORE = 'settings'
export const FOLDER_KEY = 'storage-folder'
export const META_FOLDER = '.redlark'
export const INDEX_FILE = 'index.json'

type Permission = 'granted' | 'denied' | 'prompt'
interface PermissionOptions {
  mode: 'read' | 'readwrite'
}
interface PermissionHandle {
  queryPermission(options: PermissionOptions): Promise<Permission>
  requestPermission(options: PermissionOptions): Promise<Permission>
  keys(): AsyncIterableIterator<string>
}
interface PickerWindow {
  showDirectoryPicker(options?: { id?: string; mode?: 'read' | 'readwrite'; startIn?: string }): Promise<FileSystemDirectoryHandle>
}

/** This browser can keep Redlark's files in a folder the user picks. */
export const folderSupported =
  typeof window !== 'undefined' && window.isSecureContext && 'showDirectoryPicker' in window && 'indexedDB' in window

/** The folder picked on this device, and whose it is (another account's folder isn't used). */
export interface FolderChoice {
  handle: FileSystemDirectoryHandle
  userId: string
}

/**
 * Where the storage folder stands: none picked, ready, waiting for the user's OK to open it again
 * (browsers ask again after the app has been closed, unless it was allowed on every visit), turned
 * down, or no longer there (moved or deleted).
 */
export type FolderState = 'none' | 'ready' | 'prompt' | 'denied' | 'missing'

// ---------------------------------------------------------------- the choice, kept in IndexedDB

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(FOLDER_DB, 1)
    req.onupgradeneeded = () => req.result.createObjectStore(FOLDER_STORE)
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
  })
}

async function withStore<T>(mode: IDBTransactionMode, run: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await openDb()
  try {
    return await new Promise<T>((resolve, reject) => {
      const req = run(db.transaction(FOLDER_STORE, mode).objectStore(FOLDER_STORE))
      req.onsuccess = () => resolve(req.result)
      req.onerror = () => reject(req.error)
    })
  } finally {
    db.close()
  }
}

export async function loadFolder(): Promise<FolderChoice | null> {
  if (!folderSupported) return null
  try {
    const choice = await withStore<FolderChoice | undefined>('readonly', (s) => s.get(FOLDER_KEY))
    return choice?.handle ? choice : null
  } catch {
    return null
  }
}

export async function saveFolder(choice: FolderChoice): Promise<void> {
  await withStore('readwrite', (s) => s.put(choice, FOLDER_KEY))
}

export async function forgetFolder(): Promise<void> {
  if (!folderSupported) return
  await withStore('readwrite', (s) => s.delete(FOLDER_KEY)).catch(() => undefined)
}

/** Ask the user to pick a folder. Null when they close the picker. */
export async function pickFolder(): Promise<FileSystemDirectoryHandle | null> {
  try {
    return await (window as unknown as PickerWindow).showDirectoryPicker({
      id: 'redlark-storage',
      mode: 'readwrite',
      startIn: 'documents',
    })
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') return null
    throw e
  }
}

/**
 * Whether Redlark can read and write the folder. With ``ask``, asks the user if needed (this has to
 * follow a tap or click).
 */
export async function folderAccess(handle: FileSystemDirectoryHandle, ask = false): Promise<Exclude<FolderState, 'none'>> {
  const h = handle as unknown as PermissionHandle
  const options: PermissionOptions = { mode: 'readwrite' }
  let state = await h.queryPermission(options)
  if (state !== 'granted' && ask) state = await h.requestPermission(options)
  if (state !== 'granted') return state
  try {
    // A folder that was moved or deleted can't be listed.
    for await (const _ of h.keys()) break
  } catch {
    return 'missing'
  }
  return 'ready'
}

// ---------------------------------------------------------------- reading and writing files

/** A name a folder can have on Windows, macOS and Android. */
export function safeFolderName(name: string): string {
  // eslint-disable-next-line no-control-regex
  const clean = name.replace(/[<>:"/\\|?*\x00-\x1f]/g, '').trim().replace(/[. ]+$/, '')
  return clean || 'Untitled'
}

/** One folder name per library, with " (2)" and so on when two would be the same. */
export function libraryFolderNames(libraries: { id: string; name: string }[]): Record<string, string> {
  const used = new Set<string>()
  const out: Record<string, string> = {}
  for (const lib of libraries) {
    const base = safeFolderName(lib.name)
    let name = base
    for (let n = 2; used.has(name.toLowerCase()); n++) name = `${base} (${n})`
    used.add(name.toLowerCase())
    out[lib.id] = name
  }
  return out
}

/** A short, steady hash (FNV-1a) of a text, to tell whether a file needs writing again. */
export function hashText(text: string): string {
  let h = 0x811c9dc5
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i)
    h = Math.imul(h, 0x01000193)
  }
  return (h >>> 0).toString(16).padStart(8, '0')
}

const parts = (path: string) => path.split('/').filter(Boolean)

async function folderAt(root: FileSystemDirectoryHandle, names: string[], create: boolean): Promise<FileSystemDirectoryHandle> {
  let dir = root
  for (const name of names) dir = await dir.getDirectoryHandle(name, { create })
  return dir
}

export async function readFile(root: FileSystemDirectoryHandle, path: string): Promise<File> {
  const p = parts(path)
  const dir = await folderAt(root, p.slice(0, -1), false)
  return (await dir.getFileHandle(p[p.length - 1])).getFile()
}

export async function writeFile(root: FileSystemDirectoryHandle, path: string, data: string | Blob | ReadableStream<Uint8Array>): Promise<void> {
  const p = parts(path)
  const dir = await folderAt(root, p.slice(0, -1), true)
  const writable = await (await dir.getFileHandle(p[p.length - 1], { create: true })).createWritable()
  if (data instanceof ReadableStream) {
    await data.pipeTo(writable) // closes it
    return
  }
  try {
    await writable.write(data)
    await writable.close()
  } catch (e) {
    await writable.abort().catch(() => undefined)
    throw e
  }
}

/** Remove a file Redlark wrote, then each folder above it that's left empty (never the picked folder). */
export async function removeFile(root: FileSystemDirectoryHandle, path: string): Promise<void> {
  const p = parts(path)
  try {
    const dir = await folderAt(root, p.slice(0, -1), false)
    await dir.removeEntry(p[p.length - 1])
  } catch {
    return // already gone
  }
  for (let depth = p.length - 1; depth > 0; depth--) {
    try {
      const parent = await folderAt(root, p.slice(0, depth - 1), false)
      await parent.removeEntry(p[depth - 1]) // fails when the folder isn't empty
    } catch {
      return
    }
  }
}

// ---------------------------------------------------------------- the folder as the device's store

/** What the offline code saves into: the browser's Cache, or the storage folder (same methods). */
export interface DeviceStore {
  match(request: RequestInfo | URL): Promise<Response | undefined>
  put(request: RequestInfo | URL, response: Response): Promise<void>
  delete(request: RequestInfo | URL): Promise<boolean>
  keys(): Promise<ReadonlyArray<Request>>
}

interface IndexEntry {
  path: string // from the picked folder
  type: string // content type
  hash?: string // JSON answers: a hash of the text, to skip rewriting it unchanged
}

/** .redlark/index.json: what the app wrote where. The service worker reads ``answers``. */
export interface FolderIndex {
  version: 1
  user: string
  /** Address (path and query) -> the file with the server's answer. */
  answers: Record<string, IndexEntry>
  /** Library id -> its folder and the song and set files written there (path -> hash). */
  libraries: Record<string, { folder: string; texts: Record<string, string> }>
}

const INDEX_PATH = `${META_FOLDER}/${INDEX_FILE}`

/**
 * The storage folder, used like a Cache by the offline code: each saved answer is a file, and
 * attachments placed with ``place`` go into their library's Attachments folder under their own names.
 * Only files Redlark wrote (listed in its index) are ever replaced or removed.
 */
export class FolderStore implements DeviceStore {
  private places = new Map<string, string>()
  private dirty = false

  readonly root: FileSystemDirectoryHandle
  readonly index: FolderIndex
  private origin: string

  constructor(root: FileSystemDirectoryHandle, index: FolderIndex, origin = globalThis.location?.origin ?? 'http://localhost') {
    this.root = root
    this.index = index
    this.origin = origin
  }

  static async open(root: FileSystemDirectoryHandle, userId: string, origin?: string): Promise<FolderStore> {
    let index: FolderIndex | null = null
    try {
      index = JSON.parse(await (await readFile(root, INDEX_PATH)).text()) as FolderIndex
    } catch {
      /* a new folder */
    }
    // Another account's files stay where they are; this account keeps its own list.
    if (!index || index.version !== 1 || index.user !== userId) index = { version: 1, user: userId, answers: {}, libraries: {} }
    index.answers ??= {}
    index.libraries ??= {}
    return new FolderStore(root, index, origin)
  }

  private key(request: RequestInfo | URL): string {
    const raw = typeof request === 'string' ? request : request instanceof URL ? request.href : request.url
    const url = new URL(raw, this.origin)
    return url.pathname + url.search
  }

  /** Where the next ``put`` of this address goes (an attachment's own file name). */
  place(request: RequestInfo | URL, path: string): void {
    this.places.set(this.key(request), path)
  }

  async match(request: RequestInfo | URL): Promise<Response | undefined> {
    const entry = this.index.answers[this.key(request)]
    if (!entry) return undefined
    try {
      const file = await readFile(this.root, entry.path)
      return new Response(file, { headers: { 'content-type': entry.type } })
    } catch {
      return undefined
    }
  }

  async put(request: RequestInfo | URL, response: Response): Promise<void> {
    const key = this.key(request)
    const before = this.index.answers[key]
    const placed = this.places.get(key)
    const type = response.headers.get('content-type') || 'application/octet-stream'
    let entry: IndexEntry
    if (placed) {
      entry = { path: placed, type }
      await writeFile(this.root, placed, response.body ?? (await response.blob()))
    } else {
      const text = await response.text()
      entry = { path: `${META_FOLDER}/answers/${hashText(key)}.json`, type, hash: hashText(text) }
      if (!(before && before.path === entry.path && before.hash === entry.hash)) await writeFile(this.root, entry.path, text)
    }
    if (before && before.path !== entry.path) await removeFile(this.root, before.path)
    this.index.answers[key] = entry
    this.dirty = true
  }

  async delete(request: RequestInfo | URL): Promise<boolean> {
    const key = this.key(request)
    const entry = this.index.answers[key]
    if (!entry) return false
    await removeFile(this.root, entry.path)
    delete this.index.answers[key]
    this.dirty = true
    return true
  }

  async keys(): Promise<ReadonlyArray<Request>> {
    return Object.keys(this.index.answers).map((k) => new Request(new URL(k, this.origin)))
  }

  /** Write a library's song and set files into its folder, and remove ones it no longer has. */
  async writeTexts(libraryId: string, folder: string, files: { file: string; text: string }[]): Promise<void> {
    const before = this.index.libraries[libraryId]
    const old = before?.texts ?? {}
    const texts: Record<string, string> = {}
    for (const f of files) {
      const path = `${folder}/${f.file}`
      const hash = hashText(f.text)
      texts[path] = hash
      if (old[path] !== hash) await writeFile(this.root, path, f.text)
    }
    for (const path of Object.keys(old)) if (!(path in texts)) await removeFile(this.root, path)
    this.index.libraries[libraryId] = { folder, texts }
    this.dirty = true
  }

  /** Remove a library's song and set files (it's no longer kept on this device). */
  async forgetTexts(libraryId: string): Promise<void> {
    const before = this.index.libraries[libraryId]
    if (!before) return
    for (const path of Object.keys(before.texts)) await removeFile(this.root, path)
    delete this.index.libraries[libraryId]
    this.dirty = true
  }

  /** Library ids with files in the folder. */
  libraryIds(): string[] {
    return Object.keys(this.index.libraries)
  }

  async save(): Promise<void> {
    if (!this.dirty) return
    await writeFile(this.root, INDEX_PATH, JSON.stringify(this.index))
    this.dirty = false
  }
}
