import { defineStore } from 'pinia'
import { computed, ref, watch, watchEffect } from 'vue'
import { api, ApiError } from '../lib/api'
import { chordColor } from '../lib/chordColor'
import { applyColors } from '../lib/colors'
import { libraryForLastSet, readLastSet } from '../lib/lastSet'
import type { SearchField } from '../lib/search'
import type { AppInfo, LibraryInfo, Org, SongLayout, SongListMode, SongSummary, Theme, ViewMode } from '../lib/types'

const LS_THEME = 'redlark.theme'
const LS_VIEW = 'redlark.view'
const LS_LIB = 'redlark.library' // the library last open
const LS_DEFAULT_LIB = 'redlark.defaultLibrary' // the library to open first, chosen on the Libraries page
const LS_SONG_LIST = 'redlark.songList'
const LS_ALL = 'redlark.allLibraries' // "All libraries" picked in the Songs panel
const LS_LAYOUT = 'redlark.layout' // song preview layout
const LS_ORG = 'redlark.org' // the organization picked in the top bar (hosted app)

function lsGet(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

const THEMES: Theme[] = ['system', 'light', 'dark']

// The device's own light/dark setting, kept up to date while the app is open.
function systemDarkRef() {
  const mq = typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null
  const r = ref(!!mq?.matches)
  mq?.addEventListener?.('change', (e) => (r.value = e.matches))
  return r
}

function lsSet(key: string, value: string): void {
  try {
    localStorage.setItem(key, value)
  } catch {
    /* private mode */
  }
}

export const useAppStore = defineStore('app', () => {
  const info = ref<AppInfo | null>(null)
  // Hosted app: someone can belong to several organizations (churches, or a private one of their
  // own) and works in one at a time, picked in the top bar. allLibraries is every library they can
  // open; libraries is the picked organization's, which is all the rest of the app sees.
  const allLibraries = ref<LibraryInfo[]>([])
  const libraries = ref<LibraryInfo[]>([])
  const orgs = ref<Org[]>([])
  const orgsLoaded = ref(false)
  const orgId = ref<string>(lsGet(LS_ORG) || '')
  const org = computed(() => orgs.value.find((o) => o.id === orgId.value) ?? null)
  const libraryId = ref<string>('')
  const defaultLibraryId = ref<string>(lsGet(LS_DEFAULT_LIB) || '')
  const songs = ref<SongSummary[]>([])
  const songsLoading = ref(false)
  // Theme: 'system' (the default) follows the device; 'light' or 'dark' overrides it.
  const storedTheme = lsGet(LS_THEME) as Theme | null
  const theme = ref<Theme>(storedTheme && THEMES.includes(storedTheme) ? storedTheme : 'system')
  const systemDark = systemDarkRef()
  // Setting `dark` (the moon button) picks Light or Dark explicitly.
  const dark = computed<boolean>({
    get: () => (theme.value === 'system' ? systemDark.value : theme.value === 'dark'),
    set: (v) => (theme.value = v ? 'dark' : 'light'),
  })
  const view = ref<ViewMode>((lsGet(LS_VIEW) as ViewMode) || 'chords')
  const layout = ref<SongLayout>(lsGet(LS_LAYOUT) === 'fit' ? 'fit' : 'standard')
  // Chords in the theme blue (the default) or the lyrics' colour; saved on this device by lib/chordColor.
  const highlightChords = computed<boolean>({
    get: () => chordColor.value !== 'plain',
    set: (v) => (chordColor.value = v ? 'accent' : 'plain'),
  })
  // Song list rows stay compact unless the user asks to see tag chips.
  const songListMode = ref<SongListMode>(lsGet(LS_SONG_LIST) === 'tags' ? 'tags' : 'compact')
  const songSearch = ref('')
  // Advanced search: which field to look in (everything, the default, as the song list always has).
  const songSearchField = ref<SearchField>('all')
  // "All libraries" picked in the Songs panel's library picker: the song list shows every library's
  // songs. libraryId stays the library the set, new songs and the other pages work on.
  const songsFromAll = ref(lsGet(LS_ALL) === '1')
  // Hosted app: the organization's home for sets made with "All libraries" picked (made on first use).
  const sharedSetsId = ref('')
  // Other libraries' song lists, loaded when the song list shows all libraries.
  const librarySongs = ref<Record<string, SongSummary[]>>({})
  const toast = ref<{ text: string; error: boolean } | null>(null)
  let toastTimer: ReturnType<typeof setTimeout> | undefined

  const isLocal = computed(() => info.value?.mode === 'local')
  const user = computed(() => info.value?.user ?? null)
  const library = computed(() => libraries.value.find((l) => l.id === libraryId.value) ?? null)
  const canEdit = computed(() => !!library.value && library.value.role !== 'viewer')
  const needsLogin = computed(() => info.value?.mode === 'server' && !info.value.user)
  // Where the Set panel's sets live: the open library, or with "All libraries" the organization's
  // own home for them, whose sets can hold songs from any of its libraries.
  const setsShared = computed(() => songsFromAll.value && libraries.value.length > 1 && !!sharedSetsId.value)
  const setsLibraryId = computed(() => (setsShared.value ? sharedSetsId.value : libraryId.value))
  // The server lets anyone who can edit one of the org's libraries edit its shared sets.
  const canEditSets = computed(() =>
    setsShared.value
      ? libraries.value.some((l) => l.org_id === library.value?.org_id && l.role !== 'viewer')
      : canEdit.value,
  )

  watch(theme, (v) => lsSet(LS_THEME, v))
  // Settings > Colors: the color theme and chord color on the page. After App.vue's own dark-mode
  // effect, so the browser bar gets the theme's header color.
  watchEffect(() => applyColors(dark.value), { flush: 'post' })
  watch(defaultLibraryId, (v) => lsSet(LS_DEFAULT_LIB, v))
  watch(orgId, (v) => lsSet(LS_ORG, v))
  watch(view, (v) => lsSet(LS_VIEW, v))
  watch(layout, (v) => lsSet(LS_LAYOUT, v))
  watch(songListMode, (v) => lsSet(LS_SONG_LIST, v))
  watch(songsFromAll, (v) => lsSet(LS_ALL, v ? '1' : ''))
  // Find (or make) the shared sets home when "All libraries" is picked in the hosted app.
  watch(
    [songsFromAll, library, () => libraries.value.length],
    async ([all, lib, count]) => {
      sharedSetsId.value = lib?.shared_sets_id || ''
      if (!all || !lib?.org_id || count < 2 || lib.shared_sets_id || isLocal.value) return
      try {
        const { library_id } = await api.sharedSets(lib.org_id)
        for (const l of libraries.value) if (l.org_id === lib.org_id) l.shared_sets_id = library_id
        if (library.value?.org_id === lib.org_id) sharedSetsId.value = library_id
      } catch (e) {
        fail(e)
      }
    },
    { immediate: true },
  )
  watch(libraryId, (v) => {
    if (v) lsSet(LS_LIB, v)
    if (isLocal.value && v && info.value?.active_library !== v) {
      api.updateSettings({ active_library: v }).catch(() => {})
    }
  })

  function notify(text: string, error = false) {
    toast.value = { text, error }
    clearTimeout(toastTimer)
    toastTimer = setTimeout(() => (toast.value = null), error ? 6000 : 3000)
  }

  function fail(e: unknown) {
    notify(e instanceof Error ? e.message : String(e), true)
  }

  async function load() {
    info.value = await api.info()
    // Desktop app: the theme saved in its settings file, unless this window already has one.
    const saved = info.value.theme
    if (storedTheme === null && saved && THEMES.includes(saved)) theme.value = saved
    if (lsGet(LS_VIEW) === null && info.value.default_view) view.value = info.value.default_view
    if (needsLogin.value) return
    await loadLibraries()
  }

  async function loadLibraries() {
    try {
      allLibraries.value = await api.libraries()
    } catch (e) {
      if (e instanceof ApiError && e.status === 401 && info.value) {
        info.value.user = null
        return
      }
      throw e
    }
    await loadOrgs()
    pickOrg()
    await showOrg()
  }

  /** The organizations this person belongs to (and, for site admins, the others). With no signal,
   * the ones their saved libraries are in. */
  async function loadOrgs() {
    if (isLocal.value || !info.value?.user) {
      orgs.value = []
      orgsLoaded.value = false
      return
    }
    try {
      orgs.value = await api.orgs()
      orgsLoaded.value = true
    } catch {
      const seen = new Map<string, Org>()
      for (const l of allLibraries.value) {
        if (l.org_id && !seen.has(l.org_id)) seen.set(l.org_id, { id: l.org_id, name: l.org_name || '', role: 'member', member: true })
      }
      orgs.value = [...seen.values()]
      orgsLoaded.value = true
    }
  }

  /** Which organization to show: the one picked before, else the one of the library that opens first. */
  function pickOrg() {
    const mine = orgs.value.filter((o) => o.member !== false)
    if (orgs.value.some((o) => o.id === orgId.value)) return
    const lastSetLib = libraryForLastSet(readLastSet(), info.value?.user?.id ?? null, allLibraries.value)
    const preferred = [lastSetLib, defaultLibraryId.value, lsGet(LS_LIB)]
    const lib = preferred.map((id) => allLibraries.value.find((l) => l.id === id)).find((l) => l?.org_id)
    orgId.value = lib?.org_id || mine[0]?.id || ''
  }

  /** The picked organization's libraries, and the library to open in it. */
  async function showOrg() {
    const picked = org.value
    if (!picked) {
      libraries.value = allLibraries.value
    } else if (picked.member === false) {
      // A site admin looking at an organization they don't belong to.
      libraries.value = await api.libraries(picked.id).catch((e) => {
        fail(e)
        return []
      })
    } else {
      libraries.value = allLibraries.value.filter((l) => !l.org_id || l.org_id === picked.id)
    }
    // The library of the set last open in the Set panel comes first, so a refresh brings that set back
    // (stores/set reopens it) even when another library is the one to open first.
    const lastSetLib = libraryForLastSet(readLastSet(), info.value?.user?.id ?? null, libraries.value)
    const preferred = [libraryId.value, lastSetLib, defaultLibraryId.value, info.value?.active_library, lsGet(LS_LIB)]
    const pick = preferred.find((id) => id && libraries.value.some((l) => l.id === id))
    libraryId.value = pick || libraries.value[0]?.id || ''
    await loadSongs()
  }

  /** Work in another organization: its libraries, teams and sets. */
  async function switchOrg(id: string) {
    if (id === orgId.value) return
    orgId.value = id
    songSearch.value = ''
    librarySongs.value = {}
    await showOrg()
  }

  async function loadSongs() {
    if (!libraryId.value) {
      songs.value = []
      return
    }
    songsLoading.value = true
    try {
      songs.value = await api.songs(libraryId.value)
    } catch (e) {
      songs.value = []
      fail(e)
    } finally {
      songsLoading.value = false
    }
  }

  /** A library's songs for the song list showing all libraries: the open library's list, or another one's, loaded once. */
  async function loadLibrarySongs(id: string, force = false): Promise<SongSummary[]> {
    if (id === libraryId.value) return songs.value
    if (!force && librarySongs.value[id]) return librarySongs.value[id]
    const list = await api.songs(id)
    librarySongs.value = { ...librarySongs.value, [id]: list }
    return list
  }

  async function logout() {
    await api.logout()
    if (info.value) info.value.user = null
    libraries.value = []
    allLibraries.value = []
    orgs.value = []
    orgsLoaded.value = false
    songs.value = []
    librarySongs.value = {}
  }

  watch(libraryId, (v, old) => {
    if (old && v !== old) {
      songSearch.value = ''
      loadSongs()
    }
  })

  return {
    info, libraries, allLibraries, orgs, orgsLoaded, orgId, org, libraryId, defaultLibraryId, songs, songsLoading, theme, dark, view, layout, highlightChords, songListMode, songSearch, toast,
    songSearchField, songsFromAll, librarySongs, sharedSetsId, setsShared, setsLibraryId, canEditSets,
    isLocal, user, library, canEdit, needsLogin,
    load, loadLibraries, loadOrgs, switchOrg, loadSongs, loadLibrarySongs, logout, notify, fail,
  }
})
