import { defineStore } from 'pinia'
import { computed, ref, watch } from 'vue'
import { api } from '../lib/api'
import { isValidKey } from '../lib/chords'
import { hasOwnName, nameForDate, savedName } from '../lib/setName'
import type { Person, SongSummary } from '../lib/types'
import { readUnsavedSet, unsavedSetFor, writeUnsavedSet } from '../lib/unsavedSet'
import { useAppStore } from './app'

export interface SetEntry {
  uid: number // unique per entry so the same song can appear twice
  songId: string
  title: string
  key: string // '' until chosen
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

  function add(song: SongSummary, key = '') {
    const entry = { uid: nextUid++, songId: song.id, title: song.title, key: key || song.key || '' }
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

  async function open(setId: string) {
    const app = useAppStore()
    const data = await api.set(app.libraryId, setId)
    const titles = new Map(app.songs.map((s) => [s.id, s.title]))
    entries.value = data.items
      .filter((i) => i.song_id && titles.has(i.song_id))
      .map((i) => ({ uid: nextUid++, songId: i.song_id!, title: titles.get(i.song_id!)!, key: i.key }))
    const missing = data.items.filter((i) => !i.song_id || !titles.has(i.song_id)).map((i) => i.name)
    name.value = data.name
    date.value = data.date || ''
    namedFor = date.value
    naming.value = hasOwnName(data.name, date.value)
    rosterTeamId.value = null
    roster.value = []
    if (app.library?.org_id) {
      try {
        const r = await api.roster(app.libraryId, setId)
        rosterTeamId.value = r.team_id
        roster.value = r.people
      } catch {
        /* roster is extra; the set still opens */
      }
    }
    selectedUid.value = null
    dirty.value = false
    if (missing.length) app.notify(`Not in this library: ${missing.join(', ')}`, true)
  }

  async function save() {
    const app = useAppStore()
    saving.value = true
    try {
      const saved = await api.saveSet(app.libraryId, saveName.value, date.value, items())
      name.value = saved.name
      if (app.library?.org_id) {
        await api.saveRoster(app.libraryId, saved.id, {
          team_id: rosterTeamId.value,
          person_ids: roster.value.map((p) => p.id),
        })
      }
      dirty.value = false
      app.notify(`Saved set "${saved.name}"`)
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
  watch(
    [name, date, naming, entries, dirty, rosterTeamId, roster],
    () => {
      if (!restoreDone) return
      if (!dirty.value || !entries.value.length) return writeUnsavedSet(null)
      writeUnsavedSet({
        user: app.user?.id ?? null,
        library: app.libraryId,
        name: name.value,
        date: date.value,
        naming: naming.value,
        entries: entries.value.map((e) => ({ songId: e.songId, key: e.key })),
        rosterTeamId: rosterTeamId.value,
        roster: roster.value,
      })
    },
    { deep: true },
  )

  // Bring the unsaved set back once its library's songs have loaded: after a refresh, or on
  // switching back to that library with an empty set panel.
  watch(
    () => [app.libraryId, app.songsLoading, app.songs] as const,
    ([lib, loading, songs]) => {
      if (!lib || loading || !songs.length || triedFor === lib) return
      triedFor = lib
      restoreDone = true
      const d = readUnsavedSet()
      if (!d || entries.value.length || dirty.value) return
      const kept = unsavedSetFor(d, lib, app.user?.id ?? null, songs)
      if (!kept) return
      entries.value = kept.map((e) => ({ uid: nextUid++, ...e }))
      name.value = d.name || ''
      date.value = typeof d.date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(d.date) ? d.date : ''
      namedFor = date.value
      naming.value = typeof d.naming === 'boolean' ? d.naming : hasOwnName(name.value, date.value)
      rosterTeamId.value = d.rosterTeamId ?? null
      roster.value = Array.isArray(d.roster) ? d.roster : []
      dirty.value = true
      app.notify('Brought back your unsaved set')
    },
    { immediate: true },
  )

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
