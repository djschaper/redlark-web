/* Redlark service worker: lets the installed app open with no signal.
 *
 * Built by the `redlark-service-worker` plugin in vite.config.ts, which fills in BUILD below with
 * this build's version and file list, and served at /sw.js.
 *
 * - The app itself (index.html, scripts, styles, fonts, icons) is saved when the worker installs.
 * - Song, set and library reads (GET /api/...) go to the server first and fall back to the copy
 *   saved on the device when there's no connection. The page saves every song and the newest sets
 *   ahead of time (src/stores/offline.ts); anything else opened while online is saved as it's read.
 * - Song files (sheet music PDFs, recordings) are read from the device when saved there.
 * - Changes (POST, PUT, PATCH, DELETE) always go to the server.
 * - With a storage folder picked (src/lib/folder.ts), songs, sets and song files are read from that
 *   folder instead, and nothing but the account and the list of libraries is kept in the browser.
 *
 * Cache names are shared with src/lib/offline.ts, and the folder's names and index with
 * src/lib/folder.ts: keep them in step.
 */

const BUILD = __REDLARK_BUILD__

const SHELL_CACHE = `redlark-shell-${BUILD.version}`
const API_CACHE = 'redlark-api-v1'
const FILES_CACHE = 'redlark-files-v1'
// Set on answers that came from the device, so the page can say it's offline.
const FROM_DEVICE = 'x-redlark-offline'
// A slow connection falls back to the saved copy after this long (and keeps the newer answer for later).
const API_TIMEOUT_MS = 4000

// Reads that are kept for offline use. Exports, imports, sync and sign-in are never kept.
const API_READS = [
  /^\/api\/info$/,
  /^\/api\/libraries$/,
  /^\/api\/libraries\/[^/]+\/(songs|sets|tags)$/,
  /^\/api\/libraries\/[^/]+\/songs\/[^/]+$/,
  /^\/api\/libraries\/[^/]+\/songs\/[^/]+\/attachments$/,
  /^\/api\/libraries\/[^/]+\/sets\/[^/]+$/,
]
const FILE_CONTENT = /^\/api\/libraries\/[^/]+\/attachments\/[^/]+\/content$/
// Reads that stay in the browser even with a storage folder, so the app opens and can ask for the folder.
const BROWSER_READS = [/^\/api\/info$/, /^\/api\/libraries$/]

const FOLDER_DB = 'redlark'
const FOLDER_STORE = 'settings'
const FOLDER_KEY = 'storage-folder'
const FOLDER_INDEX = ['.redlark', 'index.json']
// Answers from folderRead when the folder is picked but Redlark may not open it until the user says so.
const FOLDER_BLOCKED = 'blocked'

self.addEventListener('install', (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(SHELL_CACHE)
      await cache.addAll(BUILD.files.map((f) => new Request(`/${f}`, { cache: 'reload' })))
      await self.skipWaiting()
    })(),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      for (const name of await caches.keys()) {
        if (name.startsWith('redlark-shell-') && name !== SHELL_CACHE) await caches.delete(name)
      }
      await self.clients.claim()
    })(),
  )
})

self.addEventListener('fetch', (event) => {
  const request = event.request
  if (request.method !== 'GET') return
  const url = new URL(request.url)
  if (url.origin !== self.location.origin) return

  if (request.mode === 'navigate') {
    event.respondWith(page(request))
  } else if (FILE_CONTENT.test(url.pathname)) {
    event.respondWith(songFile(request))
  } else if (API_READS.some((re) => re.test(url.pathname))) {
    event.respondWith(apiRead(event, request))
  } else if (!url.pathname.startsWith('/api/')) {
    event.respondWith(appFile(request))
  }
})

/** Pages: always the latest app when online; the saved app when not. */
async function page(request) {
  try {
    const res = await fetch(request)
    if (res.status < 502) return res
  } catch {
    /* offline */
  }
  const cache = await caches.open(SHELL_CACHE)
  return (await cache.match('/index.html')) || (await cache.match('/')) || offlineAnswer()
}

/** Scripts, styles, fonts and icons: from the device when saved (their names change with each build). */
async function appFile(request) {
  const cache = await caches.open(SHELL_CACHE)
  const saved = await cache.match(request, { ignoreSearch: true })
  return saved || fetch(request)
}

/** Song and set reads: the server first, the device's copy when the server can't be reached. */
async function apiRead(event, request) {
  const cache = await caches.open(API_CACHE)
  const pathname = new URL(request.url).pathname
  const folder = BROWSER_READS.some((re) => re.test(pathname)) ? null : await storageFolder()
  // With a storage folder, the page saves songs and sets there (src/stores/offline.ts), not here.
  const network = fetch(request).then(async (res) => {
    if (res.ok && !folder) await cache.put(request, res.clone())
    return res
  })
  const deviceCopy = async () => {
    if (folder) {
      const saved = await folderRead(folder, request.url)
      if (saved) return saved
    }
    return cache.match(request, { ignoreVary: true })
  }
  // A late answer still updates the saved copy after the page has been given it.
  event.waitUntil(network.catch(() => undefined))

  let timer
  const timeout = new Promise((resolve) => (timer = setTimeout(() => resolve('timeout'), API_TIMEOUT_MS)))
  try {
    const res = await Promise.race([network, timeout])
    if (res !== 'timeout' && res.status < 502) return res
    // Timed out, or the server is down behind its proxy (502-504): use the saved copy if there is one.
    const saved = await deviceCopy()
    if (saved && saved !== FOLDER_BLOCKED) return fromDevice(saved)
    return res === 'timeout' ? await network : res
  } catch {
    const saved = await deviceCopy()
    if (saved === FOLDER_BLOCKED) return offlineAnswer(FOLDER_BLOCKED)
    return saved ? fromDevice(saved) : offlineAnswer()
  } finally {
    clearTimeout(timer)
  }
}

/** Sheet music and recordings saved on the device, with byte ranges for the audio player. */
async function songFile(request) {
  const cache = await caches.open(FILES_CACHE)
  const folder = await storageFolder()
  let saved = folder ? await folderRead(folder, request.url) : undefined
  const blocked = saved === FOLDER_BLOCKED
  if (folder && (!saved || blocked)) {
    // Not in the storage folder (yet): the server, so the page can save it there, else any older copy.
    try {
      return await fetch(request)
    } catch {
      saved = await cache.match(request.url)
      if (!saved) return offlineAnswer(blocked ? FOLDER_BLOCKED : '')
    }
  }
  if (!saved) saved = await cache.match(request.url)
  if (!saved) {
    try {
      return await fetch(request)
    } catch {
      return offlineAnswer()
    }
  }
  const range = /^bytes=(\d*)-(\d*)$/.exec(request.headers.get('range') || '')
  if (!range) return fromDevice(saved)
  const blob = await saved.blob()
  const size = blob.size
  let start = range[1] === '' ? Math.max(0, size - Number(range[2])) : Number(range[1])
  let end = range[1] !== '' && range[2] !== '' ? Number(range[2]) : size - 1
  end = Math.min(end, size - 1)
  if (start > end || start >= size) {
    return new Response(null, { status: 416, headers: { 'content-range': `bytes */${size}` } })
  }
  start = Math.max(0, start)
  const headers = new Headers(saved.headers)
  headers.set('content-range', `bytes ${start}-${end}/${size}`)
  headers.set('content-length', String(end - start + 1))
  headers.set('accept-ranges', 'bytes')
  headers.set(FROM_DEVICE, '1')
  return new Response(blob.slice(start, end + 1), { status: 206, headers })
}

function fromDevice(saved) {
  const headers = new Headers(saved.headers)
  headers.set(FROM_DEVICE, '1')
  return new Response(saved.body, { status: saved.status, statusText: saved.statusText, headers })
}

// ---------------------------------------------------------------- the storage folder

/** The folder the user picked for Redlark's files (kept by the page in IndexedDB), or null. */
async function storageFolder() {
  try {
    const db = await new Promise((resolve, reject) => {
      const req = indexedDB.open(FOLDER_DB, 1)
      req.onupgradeneeded = () => req.result.createObjectStore(FOLDER_STORE)
      req.onsuccess = () => resolve(req.result)
      req.onerror = () => reject(req.error)
    })
    try {
      const choice = await new Promise((resolve, reject) => {
        const req = db.transaction(FOLDER_STORE, 'readonly').objectStore(FOLDER_STORE).get(FOLDER_KEY)
        req.onsuccess = () => resolve(req.result)
        req.onerror = () => reject(req.error)
      })
      return choice?.handle || null
    } finally {
      db.close()
    }
  } catch {
    return null
  }
}

let folderIndex = null // { stamp, answers } read from .redlark/index.json

async function folderFile(dir, path) {
  const names = path.split('/').filter(Boolean)
  for (const name of names.slice(0, -1)) dir = await dir.getDirectoryHandle(name)
  return (await dir.getFileHandle(names[names.length - 1])).getFile()
}

/**
 * A saved answer or song file from the storage folder: a Response, FOLDER_BLOCKED when the browser
 * hasn't been given the OK to open the folder since the app was last closed, or undefined.
 */
async function folderRead(handle, href) {
  try {
    // Not every browser offers this in a service worker; reading then tells instead (NotAllowedError).
    if (handle.queryPermission && (await handle.queryPermission({ mode: 'read' })) !== 'granted') return FOLDER_BLOCKED
  } catch {
    /* read and see */
  }
  try {
    const indexFile = await folderFile(handle, FOLDER_INDEX.join('/'))
    if (!folderIndex || folderIndex.stamp !== indexFile.lastModified) {
      folderIndex = { stamp: indexFile.lastModified, answers: JSON.parse(await indexFile.text()).answers || {} }
    }
    const url = new URL(href)
    const entry = folderIndex.answers[url.pathname + url.search]
    if (!entry) return undefined
    const file = await folderFile(handle, entry.path)
    return new Response(file, { headers: { 'content-type': entry.type || file.type || 'application/octet-stream' } })
  } catch (e) {
    return e && e.name === 'NotAllowedError' ? FOLDER_BLOCKED : undefined
  }
}

function offlineAnswer(why = '') {
  const detail =
    why === FOLDER_BLOCKED
      ? 'Redlark needs your OK to open the folder where it keeps your songs. Open Libraries and press Allow.'
      : "You're offline, and this isn't saved on this device yet."
  return new Response(JSON.stringify({ detail }), {
    status: 503,
    headers: { 'content-type': 'application/json', [FROM_DEVICE]: '1' },
  })
}
