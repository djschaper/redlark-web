// Offline use of the hosted app: the service worker (pwa/sw.js) and what the page saves on the device.
// Cache names are shared with pwa/sw.js: keep them in step.

import type { DeviceStore } from './folder'

export const API_CACHE = 'redlark-api-v1'
export const FILES_CACHE = 'redlark-files-v1'
/** Header the service worker adds to answers that came from the device instead of the server. */
export const FROM_DEVICE_HEADER = 'x-redlark-offline'
/** Event the API client sends with each answer: detail is true when it came from the device. */
export const SOURCE_EVENT = 'redlark-api-source'

export const offlineSupported =
  typeof window !== 'undefined' && 'serviceWorker' in navigator && 'caches' in window && window.isSecureContext

export async function registerServiceWorker(): Promise<void> {
  // Only the built app has a service worker; the dev server would serve stale code with one.
  if (!offlineSupported || !import.meta.env.PROD) return
  await navigator.serviceWorker.register('/sw.js')
}

/** The desktop app talks to its own computer, so it has no use for one (and drops any left over). */
export async function unregisterServiceWorker(): Promise<void> {
  if (!offlineSupported) return
  for (const reg of await navigator.serviceWorker.getRegistrations()) await reg.unregister()
}

/** Remove every song, set and file saved on this device (on log out, or a different account). */
export async function clearOfflineData(): Promise<void> {
  if (typeof caches === 'undefined') return
  await Promise.all([caches.delete(API_CACHE), caches.delete(FILES_CACHE)])
}

/** Fetch a read from the server and keep the answer on the device. Returns the parsed JSON. */
export async function saveRead<T>(cache: DeviceStore, url: string): Promise<T> {
  const res = await fetch(url, { credentials: 'same-origin', cache: 'no-store' })
  if (!res.ok) throw new Error(`${url}: ${res.status}`)
  // The service worker answered from the device: the server can't be reached, so nothing is newer.
  if (res.headers.get(FROM_DEVICE_HEADER)) throw new Error(`${url}: offline`)
  await cache.put(url, res.clone())
  return (await res.json()) as T
}

/** Keep a song file (PDF or recording) on the device unless it's already there. */
export async function saveFile(cache: DeviceStore, url: string): Promise<void> {
  if (await cache.match(url)) return
  const res = await fetch(url, { credentials: 'same-origin' })
  if (!res.ok || res.headers.get(FROM_DEVICE_HEADER)) throw new Error(`${url}: ${res.status}`)
  await cache.put(url, res)
}

/** A song file's address (sheet music or a recording). */
export const FILE_CONTENT = /^\/api\/libraries\/[^/]+\/attachments\/[^/]+\/content$/

/** Drop saved song files that are no longer wanted (recordings turned off, songs deleted). */
export async function pruneFiles(cache: DeviceStore, keep: Set<string>): Promise<void> {
  for (const req of await cache.keys()) {
    const path = new URL(req.url).pathname
    // The storage folder keeps songs and sets in the same place: only song files are pruned here.
    if (FILE_CONTENT.test(path) && !keep.has(path)) await cache.delete(req)
  }
}

/**
 * Remove the songs, sets and files the browser saved itself, keeping only the account and library
 * lists, once they're kept in the storage folder instead.
 */
export async function clearBrowserCopies(): Promise<void> {
  if (typeof caches === 'undefined') return
  await caches.delete(FILES_CACHE)
  const reads = await caches.open(API_CACHE)
  for (const req of await reads.keys()) {
    const path = new URL(req.url).pathname
    if (path !== '/api/info' && path !== '/api/libraries') await reads.delete(req)
  }
}

/** Run tasks a few at a time, so a phone on a slow connection isn't flooded. */
export async function inBatches<T>(items: T[], size: number, run: (item: T) => Promise<unknown>): Promise<number> {
  let failed = 0
  for (let i = 0; i < items.length; i += size) {
    const results = await Promise.allSettled(items.slice(i, i + size).map(run))
    failed += results.filter((r) => r.status === 'rejected').length
  }
  return failed
}

export interface StorageUse {
  usage: number
  quota: number
}

export async function storageUse(): Promise<StorageUse | null> {
  if (!navigator.storage?.estimate) return null
  const { usage = 0, quota = 0 } = await navigator.storage.estimate()
  return { usage, quota }
}

/** Ask the browser not to clear the saved sets when the phone runs low on space. */
export async function askToKeepStorage(): Promise<boolean> {
  try {
    if (!navigator.storage?.persist) return false
    return (await navigator.storage.persisted()) || (await navigator.storage.persist())
  } catch {
    return false
  }
}

export function formatBytes(n: number): string {
  if (n < 1024 * 1024) return `${Math.max(1, Math.round(n / 1024))} KB`
  if (n < 1024 * 1024 * 1024) return `${(n / (1024 * 1024)).toFixed(n < 10 * 1024 * 1024 ? 1 : 0)} MB`
  return `${(n / (1024 * 1024 * 1024)).toFixed(1)} GB`
}
