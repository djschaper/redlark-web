import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api } from '../lib/api'
import { parseCapo } from '../lib/capo'
import { parseKey } from '../lib/chords'
import type { SongPayload } from '../lib/types'
import { useAppStore } from './app'
import { useSetStore } from './set'

/** The song shown in the Preview panel. */
export const usePreviewStore = defineStore('preview', () => {
  const song = ref<SongPayload | null>(null)
  const key = ref('')
  // Capo fret for this preview: the song's own Capo when it's shown in its own key, 0 otherwise
  // (a capo written for one key doesn't fit another). Changing the key sets it back to 0.
  const capo = ref(0)
  const loading = ref(false)
  const setUid = ref<number | null>(null) // set entry being previewed, if any
  // The library the shown song is in: the open one, unless the song came from searching all libraries.
  const libraryId = ref('')
  const cache = new Map<string, SongPayload>()
  let token = 0

  async function fetchSong(songId: string, force = false, libId = ''): Promise<SongPayload> {
    const app = useAppStore()
    const lib = libId || app.libraryId
    const cacheKey = `${lib}/${songId}`
    if (!force && cache.has(cacheKey)) return cache.get(cacheKey)!
    const data = await api.song(lib, songId)
    cache.set(cacheKey, data)
    return data
  }

  async function show(songId: string, opts: { key?: string; setUid?: number | null; libraryId?: string } = {}) {
    const my = ++token
    loading.value = true
    try {
      const lib = opts.libraryId || useAppStore().libraryId
      const data = await fetchSong(songId, false, lib)
      if (my !== token) return
      song.value = data
      libraryId.value = lib
      key.value = opts.key || data.key
      capo.value = defaultCapo(data, key.value)
      setUid.value = opts.setUid ?? null
    } catch (e) {
      useAppStore().fail(e)
    } finally {
      if (my === token) loading.value = false
    }
  }

  function defaultCapo(data: SongPayload, shownKey: string): number {
    return !shownKey || parseKey(shownKey) === parseKey(data.key) ? parseCapo(data.capo) : 0
  }

  /** Changing the key of a song previewed from the set updates that set entry (v1 behaviour). */
  function changeKey(k: string) {
    key.value = k
    capo.value = 0
    if (setUid.value !== null) useSetStore().setKey(setUid.value, k)
  }

  function replace(data: SongPayload) {
    const app = useAppStore()
    cache.set(`${app.libraryId}/${data.id}`, data)
    if (song.value?.id === data.id || !song.value) {
      song.value = data
      libraryId.value = app.libraryId
      key.value = data.key
      capo.value = defaultCapo(data, data.key)
    }
  }

  function forget(songId?: string) {
    if (!songId) cache.clear()
    else for (const k of [...cache.keys()]) if (k.endsWith('/' + songId)) cache.delete(k)
    if (songId && song.value?.id === songId) song.value = null
  }

  return { song, key, capo, loading, setUid, libraryId, fetchSong, show, changeKey, replace, forget }
})
