import { defineStore } from 'pinia'
import { computed, ref, watch } from 'vue'
import { api } from '../lib/api'
import { isValidKey } from '../lib/chords'
import { hasOwnName, nameForDate, savedName } from '../lib/setName'
import type { BroughtIn, Person, SongSummary } from '../lib/types'
import { otherLibrariesIn, readUnsavedSet, unsavedSetFor, writeUnsavedSet, type UnsavedSet } from '../lib/unsavedSet'
import { useAppStore } from './app'

export interface SetEntry {
  uid: number // unique per entry so the same song can appear twice
  songId: string
  title: string
  key: string // '' until chosen
  // The library the song is in. With "All libraries" a set can take songs from any library; saving
  // copies the ones from other libraries into the set's library (see the server's _bring_in).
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
      .map((i) => ({ uid: nextUid++, songId: i.song_id!, title: titles.get(i.song_id!)!, key: i.key, libraryId: app.libraryId }))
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
      // Songs from other libraries are now this library's copies: point the entries at them.
      if (saved.items.length === entries.value.length) {
        saved.items.forEach((item, i) => {
          if (item.song_id) Object.assign(entries.value[i], { songId: item.song_id, libraryId: app.libraryId })
        })
      }
      if (app.library?.org_id) {
        await api.saveRoster(app.libraryId, saved.id, {
          team_id: rosterTeamId.value,
          person_ids: roster.value.map((p) => p.id),
        })
      }
      dirty.value = false
      app.notify(`Saved set "${saved.name}"${broughtInNote(saved.brought_in ?? [])}`)
      app.loadSongs() // refresh "last set" dots, and list any songs copied in
    } catch (e) {
      app.fail(e)
    } finally {
      saving.value = false
    }
  }

  /** The set's songs for saving or printing; a song from another library says which one. */
  function items() {
    const app = useAppStore()
    return entries.value.map((e) =>
      e.libraryId && e.libraryId !== app.libraryId
        ? { song_id: e.songId, key: e.key, library_id: e.libraryId }
        : { song_id: e.songId, key: e.key },
    )
  }

  /** " Copied 2 songs from Archive into Worship." after saving, when songs came from other libraries. */
  function broughtInNote(brought: BroughtIn[]): string {
    const app = useAppStore()
    const copied = brought.filter((b) => b.copied)
    if (!copied.length) return ''
    const from = [...new Set(copied.map((b) => app.libraries.find((l) => l.id === b.library_id)?.name ?? 'another library'))]
    const what = copied.length === 1 ? `"${copied[0].title}"` : `${copied.length} songs`
    return `. Copied ${what} from ${from.join(' and ')} into ${app.library?.name ?? 'this library'}.`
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
        entries: entries.value.map((e) =>
          e.libraryId && e.libraryId !== app.libraryId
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
    () => [app.libraryId, app.songsLoading, app.songs] as const,
    ([lib, loading, songs]) => {
      if (!lib || loading || !songs.length || triedFor === lib) return
      triedFor = lib
      restoreDone = true
      const d = readUnsavedSet()
      if (!d || entries.value.length || dirty.value) return
      restore(d, lib, songs)
    },
    { immediate: true },
  )

  async function restore(d: UnsavedSet, lib: string, songs: SongSummary[]) {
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
      if (app.libraryId !== lib || entries.value.length || dirty.value) return
    }
    const kept = unsavedSetFor(d, lib, app.user?.id ?? null, songs, others)
    if (!kept) return
    entries.value = kept.map((e) => ({ uid: nextUid++, libraryId: lib, ...e }))
    name.value = d.name || ''
    date.value = typeof d.date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(d.date) ? d.date : ''
    namedFor = date.value
    naming.value = typeof d.naming === 'boolean' ? d.naming : hasOwnName(name.value, date.value)
    rosterTeamId.value = d.rosterTeamId ?? null
    roster.value = Array.isArray(d.roster) ? d.roster : []
    dirty.value = true
    app.notify('Brought back your unsaved set')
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
