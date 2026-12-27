import { defineStore } from 'pinia'
import { computed, ref, watch } from 'vue'
import { api, ApiError } from '../lib/api'
import { isValidKey } from '../lib/chords'
import { hasOwnName, nameForDate, savedName } from '../lib/setName'
import { lastSetFor, lastSetGone, readLastSet, writeLastSet } from '../lib/lastSet'
import type { Person, SongSummary } from '../lib/types'
import { otherLibrariesIn, readUnsavedSet, unsavedSetFor, writeUnsavedSet, type UnsavedSet } from '../lib/unsavedSet'
import { useAppStore } from './app'

export interface SetEntry {
  uid: number // unique per entry so the same song can appear twice
  songId: string
  title: string
  key: string // '' until chosen
  // The library the song is in. With "All libraries" picked, sets live in the organization's own home
  // for them (app.setsLibraryId) and can hold songs from any of its libraries, where they are.
  libraryId?: string
}

let nextUid = 1

/** The set being edited in the Set panel (v1 home.js set logic). */
export const useSetStore = defineStore('set', () => {
  const name = ref('') // as typed; follows the date until changed (see lib/setName)
  const date = ref('') // the day the set is for, YYYY-MM-DD
  const naming = ref(false) // the name box is open: the set has (or is getting) a name of its own
  const entries = ref<SetEntry[]>([])
  const dirty = ref(false)
  const saving = ref(false)
  const selectedUid = ref<number | null>(null)
  // Hosted app: who plays this set, and the preset team it started from. Saved along with the set.
  const rosterTeamId = ref<string | null>(null)
  const roster = ref<Person[]>([])
  // Counts opens and clears, so a set still loading doesn't replace one opened (or a New set) since.
  let opening = 0

  const allKeysSet = computed(() => entries.value.every((e) => isValidKey(e.key)))
  const canExport = computed(() => entries.value.length > 0 && allKeysSet.value)
  const saveName = computed(() => savedName(name.value, date.value))
  const canSave = computed(() => dirty.value && !!date.value && !!saveName.value && canExport.value)

  // The last date picked: a date box cleared on the way to typing a new one leaves the name alone.
  let namedFor = ''
  function setDate(d: string) {
    if (d === date.value) return
    if (d) {
      name.value = nameForDate(name.value, namedFor, d)
      namedFor = d
    }
    date.value = d
    dirty.value = true
  }

  function customizeName() {
    naming.value = true
  }

  /** Back to the date as the name, with the name box closed. */
  function useDateAsName() {
    if (name.value !== date.value) dirty.value = true
    name.value = date.value
    naming.value = false
  }

  function add(song: SongSummary & { libraryId?: string }, key = '') {
    const app = useAppStore()
    const entry: SetEntry = {
      uid: nextUid++,
      songId: song.id,
      title: song.title,
      key: key || song.key || '',
      libraryId: song.libraryId || app.libraryId,
    }
    entries.value.push(entry)
    dirty.value = true
    return entry
  }

  function remove(uid: number) {
    entries.value = entries.value.filter((e) => e.uid !== uid)
    if (selectedUid.value === uid) selectedUid.value = null
    dirty.value = true
  }

  function setKey(uid: number, key: string) {
    const e = entries.value.find((x) => x.uid === uid)
    if (e && e.key !== key) {
      e.key = key
      dirty.value = true
    }
  }

  function startFromTeam(teamId: string | null, people: Person[]) {
    rosterTeamId.value = teamId
    roster.value = [...people]
    dirty.value = true
  }

  function addPerson(p: Person) {
    if (roster.value.some((x) => x.id === p.id)) return
    roster.value = [...roster.value, p]
    dirty.value = true
  }

  function removePerson(personId: string) {
    roster.value = roster.value.filter((p) => p.id !== personId)
    dirty.value = true
  }

  function clear() {
    opening++
    writeLastSet(null)
    name.value = ''
    date.value = ''
    namedFor = ''
    naming.value = false
    rosterTeamId.value = null
    roster.value = []
    entries.value = []
    selectedUid.value = null
    dirty.value = false
  }

  /** Open a saved set. ``reopening``: bringing back the last open set on load, which gives way to
   * anything put in the Set panel meanwhile. Returns whether the set was opened. */
  async function open(setId: string, reopening = false): Promise<boolean> {
    const app = useAppStore()
    const home = app.setsLibraryId
    const mine = ++opening
    const stale = () =>
      mine !== opening || app.setsLibraryId !== home || (reopening && (entries.value.length > 0 || dirty.value))
    const data = await api.set(home, setId)
    if (stale()) return false
    // Which library each song is in: the open one, or with shared sets any of the org's libraries.
    const where = new Map(app.songs.map((s) => [s.id, { title: s.title, libraryId: app.libraryId }]))
    if (app.setsShared) {
      const others = app.libraries.filter((l) => l.id !== app.libraryId && l.org_id === app.library?.org_id)
      const lists = await Promise.all(others.map((l) => app.loadLibrarySongs(l.id).catch(() => [])))
      others.forEach((l, i) => lists[i].forEach((s) => where.set(s.id, { title: s.title, libraryId: l.id })))
      if (stale()) return false
    }
    entries.value = data.items
      .filter((i) => i.song_id && where.has(i.song_id))
      .map((i) => ({ uid: nextUid++, songId: i.song_id!, key: i.key, ...where.get(i.song_id!)! }))
    const missing = data.items.filter((i) => !i.song_id || !where.has(i.song_id)).map((i) => i.name)
    name.value = data.name
    date.value = data.date || ''
    namedFor = date.value
    naming.value = hasOwnName(data.name, date.value)
    rosterTeamId.value = null
    roster.value = []
    selectedUid.value = null
    dirty.value = false
    keepAsLast(setId)
    if (app.library?.org_id) {
      try {
        const r = await api.roster(home, setId)
        if (mine === opening && !dirty.value) {
          rosterTeamId.value = r.team_id
          roster.value = r.people
        }
      } catch {
        /* roster is extra; the set still opens */
      }
    }
    if (missing.length) app.notify(`${app.setsShared ? 'Not found' : 'Not in this library'}: ${missing.join(', ')}`, true)
    return true
  }

  /** Remember the saved set now open, so a refresh opens it again. */
  function keepAsLast(setId: string) {
    const app = useAppStore()
    writeLastSet({
      user: app.user?.id ?? null,
      setsLibrary: app.setsLibraryId,
      setId,
      library: app.libraryId,
      shared: app.setsShared,
    })
  }

  async function save() {
    const app = useAppStore()
    // A set in one library holds only that library's songs; songs from others go in an All libraries set.
    if (!app.setsShared && entries.value.some((e) => e.libraryId && e.libraryId !== app.libraryId)) {
      app.notify('This set has songs from other libraries. Pick All libraries to save it there.', true)
      return
    }
    saving.value = true
    try {
      const home = app.setsLibraryId
      const saved = await api.saveSet(home, saveName.value, date.value, items())
      name.value = saved.name
      if (app.library?.org_id) {
        await api.saveRoster(home, saved.id, {
          team_id: rosterTeamId.value,
          person_ids: roster.value.map((p) => p.id),
        })
      }
      dirty.value = false
      keepAsLast(saved.id)
      app.notify(`Saved set "${saved.name}"${app.setsShared ? ' in All libraries' : ''}`)
      app.loadSongs() // refresh "last set" dots
    } catch (e) {
      app.fail(e)
    } finally {
      saving.value = false
    }
  }

  function items() {
    return entries.value.map((e) => ({ song_id: e.songId, key: e.key }))
  }

  // Keep the unsaved set on this device; drop the copy once it's saved, cleared or replaced by an
  // opened set. Waits until the copy from the last visit has had its chance to come back.
  const app = useAppStore()
  let restoreDone = false // the first library's songs have loaded, so saving can start
  let triedFor = '' // the library whose songs were last checked for a copy to bring back
  let reopenTried = false // the set last open has had its one chance to open again (see reopenLast)
  watch(
    [name, date, naming, entries, dirty, rosterTeamId, roster],
    () => {
      if (!restoreDone) return
      if (!dirty.value || !entries.value.length) return writeUnsavedSet(null)
      writeUnsavedSet({
        user: app.user?.id ?? null,
        library: app.setsLibraryId,
        name: name.value,
        date: date.value,
        naming: naming.value,
        entries: entries.value.map((e) =>
          e.libraryId && e.libraryId !== app.setsLibraryId
            ? { songId: e.songId, key: e.key, libraryId: e.libraryId }
            : { songId: e.songId, key: e.key },
        ),
        rosterTeamId: rosterTeamId.value,
        roster: roster.value,
      })
    },
    { deep: true },
  )

  // Bring the unsaved set back once its library's songs have loaded: after a refresh, or on
  // switching back to that library with an empty set panel.
  watch(
    () => [app.setsLibraryId, app.songsLoading, app.songs] as const,
    async ([lib, loading, songs]) => {
      if (!lib || loading || !songs.length || triedFor === lib) return
      triedFor = lib
      restoreDone = true
      if (entries.value.length || dirty.value) return
      const d = readUnsavedSet()
      // A shared set has no songs of its own library: all of them come from the org's libraries.
      // An unsaved set is newer work than the saved set last open, so it comes back first.
      const back = d ? await restore(d, lib, lib === app.libraryId ? songs : []) : false
      if (!back) await reopenLast(lib)
    },
    { immediate: true },
  )

  // Open the saved set that was open last time, once per visit, if it's in this library (or All
  // libraries home). Offline, the device's offline copy opens; a set deleted or no longer this
  // person's to open is forgotten, and the Set panel just starts empty.
  async function reopenLast(lib: string) {
    if (reopenTried || entries.value.length || dirty.value) return
    const last = lastSetFor(readLastSet(), app.user?.id ?? null)
    if (!last || last.setsLibrary !== lib) return
    reopenTried = true
    try {
      await open(last.setId, true)
    } catch (e) {
      if (e instanceof ApiError && lastSetGone(e.status)) writeLastSet(null)
    }
  }

  // Picking another library (or All libraries) leaves the open set behind once its sets live
  // somewhere else, since saving would put it there: forget it then. Within All libraries, keep
  // the library picked so a refresh starts from it.
  watch(
    () => [app.libraryId, app.songsFromAll] as const,
    ([libId, all], [oldLib, oldAll]) => {
      if (!oldLib || (libId === oldLib && all === oldAll)) return
      const last = readLastSet()
      if (!last) return
      if (last.setsLibrary !== app.setsLibraryId) writeLastSet(null)
      else if (last.library !== libId) writeLastSet({ ...last, library: libId })
    },
  )

  async function restore(d: UnsavedSet, lib: string, songs: SongSummary[]): Promise<boolean> {
    // Songs picked from other libraries need those libraries' song lists to come back.
    const others: Record<string, SongSummary[]> = {}
    const libs = otherLibrariesIn(d).filter((id) => app.libraries.some((l) => l.id === id))
    if (libs.length) {
      await Promise.all(
        libs.map((id) =>
          app.loadLibrarySongs(id).then(
            (list) => (others[id] = list),
            () => undefined,
          ),
        ),
      )
      if (app.setsLibraryId !== lib || entries.value.length || dirty.value) return true
    }
    const kept = unsavedSetFor(d, lib, app.user?.id ?? null, songs, others)
    if (!kept) return false
    entries.value = kept.map((e) => ({ uid: nextUid++, libraryId: lib, ...e }))
    name.value = d.name || ''
    date.value = typeof d.date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(d.date) ? d.date : ''
    namedFor = date.value
    naming.value = typeof d.naming === 'boolean' ? d.naming : hasOwnName(name.value, date.value)
    rosterTeamId.value = d.rosterTeamId ?? null
    roster.value = Array.isArray(d.roster) ? d.roster : []
    dirty.value = true
    app.notify('Brought back your unsaved set')
    return true
  }

  // Signing out removes the unsaved set from this device.
  watch(
    () => app.user?.id,
    (id, old) => {
      if (old && !id) {
        writeUnsavedSet(null)
        clear()
      }
    },
  )

  return {
    name,
    date,
    naming,
    saveName,
    setDate,
    customizeName,
    useDateAsName,
    entries,
    dirty,
    saving,
    selectedUid,
    rosterTeamId,
    roster,
    allKeysSet,
    canExport,
    canSave,
    add,
    remove,
    setKey,
    startFromTeam,
    addPerson,
    removePerson,
    clear,
    open,
    save,
    items,
  }
})
