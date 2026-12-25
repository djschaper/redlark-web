<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import draggable from 'vuedraggable'
import { ALL_LIBRARIES, matchSong, mergeLibraries, SEARCH_FIELDS, tagsIn, type SearchField } from '../lib/search'
import type { SongSummary } from '../lib/types'
import { useAppStore } from '../stores/app'
import { usePreviewStore } from '../stores/preview'
import { useSetStore, type SetEntry } from '../stores/set'
import Icon from './Icon.vue'
import LibrarySelect from './LibrarySelect.vue'
import ScrollTitle from './ScrollTitle.vue'
import TagChips from './TagChips.vue'

const emit = defineEmits<{ preview: []; newSong: [] }>()

/** A row in the list. Songs from another library (when searching all libraries) say which one. */
type Row = SongSummary & { libraryId?: string; libraryName?: string }

const app = useAppStore()
const set = useSetStore()
const preview = usePreviewStore()
// Kept in the store so a tag clicked in the song view can fill it in.
const search = computed({
  get: () => app.songSearch,
  set: (v: string) => (app.songSearch = v),
})
const showTags = computed(() => app.songListMode === 'tags')

// Advanced search: the field to search and the library to search in. The usual search (everything,
// in the library open now) is the default; the options open from the sliders button.
const showOptions = ref(false)
const usualSearch = computed(() => app.songSearchField === 'all' && !app.songSearchLibrary)
const searchLibrary = computed({
  get: () => app.songSearchLibrary || app.libraryId,
  set: (v: string) => (app.songSearchLibrary = v === app.libraryId ? '' : v),
})
const otherLibraries = computed(() => {
  const scope = app.songSearchLibrary
  if (!scope) return []
  return app.libraries.filter((l) => l.id !== app.libraryId && (scope === ALL_LIBRARIES || l.id === scope))
})
const loadingOthers = ref(false)

// Load the other libraries' songs when the search starts looking in them (fresh each time).
watch(
  () => otherLibraries.value.map((l) => l.id).join(','),
  async (ids) => {
    if (!ids) return
    loadingOthers.value = true
    try {
      await Promise.all(otherLibraries.value.map((l) => app.loadLibrarySongs(l.id, true)))
    } catch (e) {
      app.fail(e)
    } finally {
      loadingOthers.value = false
    }
  },
  { immediate: true },
)

// The songs searched: the open library's, unless the search looks in another library or all of them.
const pool = computed<Row[]>(() => {
  const scope = app.songSearchLibrary
  if (!scope) return app.songs
  const others = otherLibraries.value.map((l) => ({
    libraryId: l.id,
    libraryName: l.name,
    songs: app.librarySongs[l.id] ?? [],
  }))
  if (scope !== ALL_LIBRARIES) return others.flatMap((o) => o.songs.map((s) => ({ ...s, libraryId: o.libraryId, libraryName: o.libraryName })))
  const here = { libraryId: app.libraryId, libraryName: app.library?.name ?? '', songs: app.songs }
  return mergeLibraries([here, ...others])
})

// The usual search matches title, author or tag, whether or not the tags are shown.
const filtered = computed<Row[]>(() => {
  if (!search.value.trim()) return pool.value
  return pool.value.filter((s) => matchSong(s, search.value, app.songSearchField))
})

// Tags to suggest while searching by tag.
const tagOptions = computed(() => (app.songSearchField === 'tag' ? tagsIn(pool.value) : []))

const placeholder = computed(() => {
  const what = { all: 'Search songs', name: 'Search song names', artist: 'Search artists', tag: 'Search tags' }[
    app.songSearchField
  ]
  return app.songSearchLibrary === ALL_LIBRARIES ? `${what} in all libraries` : what
})

function setField(f: SearchField) {
  app.songSearchField = f
}

function resetSearch() {
  app.songSearchField = 'all'
  app.songSearchLibrary = ''
}

// A song from another library can be viewed, but a set only holds songs from its own library.
const fromOther = (song: Row) => !!song.libraryId && song.libraryId !== app.libraryId
const rowKey = (song: Row) => `${song.libraryId ?? app.libraryId}/${song.id}`
const isSelected = (song: Row) =>
  preview.song?.id === song.id && preview.setUid === null && preview.libraryId === (song.libraryId ?? app.libraryId)

function toggleTags() {
  app.songListMode = showTags.value ? 'compact' : 'tags'
}

function searchTag(tag: string) {
  search.value = tag
  // Searching names or artists wouldn't find the tag, so look in the tags instead.
  if (app.songSearchField === 'name' || app.songSearchField === 'artist') app.songSearchField = 'tag'
}

function open(song: Row) {
  preview.show(song.id, { libraryId: song.libraryId })
  emit('preview')
}

function addToSet(song: Row) {
  if (fromOther(song)) return
  set.add(song)
  app.notify(`Added "${song.title}" to the set`)
}

// Enter in the search box adds the top match, then clears the search for the next one.
function addTopResult(e: KeyboardEvent) {
  if (e.isComposing || !search.value.trim()) return
  const top = filtered.value.find((s) => !fromOther(s))
  if (!top) return
  addToSet(top)
  search.value = ''
}

// The clear (×) button: our own, since only Chromium browsers draw one for search inputs.
function clearSearch() {
  search.value = ''
  document.getElementById('song-searchbox')?.focus()
}

// Shift+Enter previews the top match without adding it; the search stays so Enter can still add it.
function previewTopResult(e: KeyboardEvent) {
  if (e.isComposing || !search.value.trim()) return
  const top = filtered.value[0]
  if (top) open(top)
}

// Dragging a song into the Set panel clones it into a set entry.
let uid = 1_000_000
function toEntry(song: SongSummary): SetEntry {
  return { uid: uid++, songId: song.id, title: song.title, key: song.key || '' }
}
</script>

<template>
  <div id="songs" class="panel">
    <h2>
      Songs
      <span v-if="app.songs.length" class="count">{{ app.songs.length }}</span>
      <span class="spacer"></span>
      <button
        class="dark-button list-mode"
        :title="showTags ? 'Hide tags in the song list' : 'Show tags in the song list'"
        :aria-label="showTags ? 'Hide tags in the song list' : 'Show tags in the song list'"
        :aria-pressed="showTags"
        @click="toggleTags"
      >
        <Icon name="tags" />
      </button>
      <button v-if="app.canEdit" class="dark-button" title="New song" aria-label="New song" @click="emit('newSong')">
        <Icon name="plus" />
      </button>
    </h2>
    <LibrarySelect class="songs-library" />
    <div id="song-searchbox-container">
      <Icon name="search" class="search-icon" />
      <input id="song-searchbox" v-model="search" type="search" :placeholder="placeholder" :aria-label="placeholder"
        :list="tagOptions.length ? 'song-tag-options' : undefined"
        @keydown.enter.exact.prevent="addTopResult"
        @keydown.shift.enter.exact.prevent="previewTopResult"
        @keydown.esc.exact.prevent="search = ''"
      />
      <button v-if="search" class="search-clear" title="Clear search" aria-label="Clear search" @click="clearSearch">
        <Icon name="xmark" />
      </button>
      <kbd v-else class="search-hint" title="Ctrl+K jumps here">Ctrl K</kbd>
      <button
        class="search-options-toggle"
        :class="{ active: !usualSearch }"
        title="Advanced search"
        aria-label="Advanced search"
        aria-controls="song-search-options"
        :aria-expanded="showOptions"
        @click="showOptions = !showOptions"
      >
        <Icon name="sliders" />
      </button>
    </div>
    <datalist id="song-tag-options">
      <option v-for="t in tagOptions" :key="t" :value="t"></option>
    </datalist>
    <div v-if="showOptions" id="song-search-options" class="search-options">
      <div class="search-option">
        <span id="search-field-label" class="search-option-label">Search by</span>
        <div class="segmented" role="group" aria-labelledby="search-field-label">
          <button
            v-for="f in SEARCH_FIELDS"
            :key="f.value"
            :aria-pressed="app.songSearchField === f.value"
            @click="setField(f.value)"
          >
            {{ f.label }}
          </button>
        </div>
      </div>
      <label v-if="app.libraries.length > 1" class="search-option">
        <span class="search-option-label">Search in</span>
        <select v-model="searchLibrary" class="text-input" aria-label="Library to search">
          <option :value="ALL_LIBRARIES">All libraries</option>
          <option v-for="lib in app.libraries" :key="lib.id" :value="lib.id">{{ lib.name }}</option>
        </select>
      </label>
      <button v-if="!usualSearch" class="search-reset" @click="resetSearch">Back to the usual search</button>
    </div>
    <div v-if="(app.songsLoading && !app.songs.length) || (loadingOthers && !filtered.length)" class="object-list"><div class="loader"></div></div>
    <div v-else-if="!app.libraryId" class="object-list empty-hint">
      <p>No library yet.</p>
      <RouterLink class="btn" to="/settings">Add a library</RouterLink>
    </div>
    <div v-else-if="search.trim() && !filtered.length" class="object-list empty-hint">
      <p>No songs found.</p>
      <button v-if="!usualSearch" class="btn secondary small" @click="resetSearch">Back to the usual search</button>
    </div>
    <draggable
      v-else
      :list="filtered"
      :item-key="rowKey"
      tag="ul"
      id="song-list"
      class="object-list"
      :group="{ name: 'songs', pull: 'clone', put: false }"
      :sort="false"
      :clone="toEntry"
      :delay="250"
      :delay-on-touch-only="true"
      filter=".from-other-library"
      :prevent-on-filter="false"
    >
      <template #item="{ element: song }">
        <li
          class="song"
          :class="{
            selected: isSelected(song),
            'with-tags': showTags && song.tags?.length,
            'from-other-library': fromOther(song),
          }"
        >
          <div v-if="showTags && song.tags?.length" class="song-main" @click="open(song)">
            <ScrollTitle class="song-title-container" :text="song.title" />
            <TagChips :tags="song.tags" clickable @pick="searchTag" />
          </div>
          <ScrollTitle v-else class="song-title-container" :text="song.title" @click="open(song)" />
          <span
            class="recent"
            v-if="song.recency > 0"
            :style="{ opacity: song.recency }"
            :title="`Last set: ${song.last_set}`"
          ><Icon name="circle" /></span>
          <span v-if="fromOther(song)" class="song-library" :title="`In the ${song.libraryName} library`">{{ song.libraryName }}</span>
          <button v-else class="add" title="Add to set" aria-label="Add to set" @click.stop="addToSet(song)"><Icon name="plus" /></button>
        </li>
      </template>
    </draggable>
  </div>
</template>

<style>
#songs {
  width: 300px;
  min-width: 300px;
}

.songs-library {
  margin: 0 0 8px 4px;
}

#song-searchbox-container {
  margin-bottom: 8px;
  border-radius: var(--radius);
  border: 1px solid var(--border-strong);
  display: flex;
  align-items: center;
  gap: 2px;
  padding: 0 8px 0 10px;
  background-color: var(--surface);
  min-height: var(--control-h);
  box-sizing: border-box;
  color: var(--text-2);
  transition: border-color 0.12s, box-shadow 0.12s;
}

#song-searchbox-container:focus-within {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--focus-ring);
}

#song-searchbox {
  border: none;
  background-color: transparent;
  font-size: 14px;
  padding: 6px;
  flex-grow: 1;
  min-width: 0;
  height: 100%;
  color: var(--text);
  outline: none;
}

#song-searchbox::placeholder {
  color: var(--text-2);
}

/* Hide the browser's own clear button (Chromium only); .search-clear replaces it everywhere. */
#song-searchbox::-webkit-search-cancel-button {
  -webkit-appearance: none;
  appearance: none;
  display: none;
}

.search-clear {
  background: none;
  border: none;
  border-radius: 6px;
  padding: 4px;
  color: inherit;
  cursor: pointer;
  display: flex;
  align-items: center;
  font-size: inherit;
}

.search-clear:hover {
  background: var(--hover-bg);
  color: var(--text);
}

.search-hint {
  flex-shrink: 0;
}

.search-options-toggle {
  background: none;
  border: none;
  border-radius: 6px;
  padding: 4px 5px;
  margin-left: 2px;
  color: inherit;
  cursor: pointer;
  display: flex;
  align-items: center;
  font-size: inherit;
}

.search-options-toggle:hover,
.search-options-toggle[aria-expanded='true'] {
  background: var(--hover-bg);
  color: var(--text);
}

/* Not the usual search: the button stays lit so it's clear the list is filtered differently. */
.search-options-toggle.active {
  background: var(--accent-soft);
  color: var(--accent-text);
}

.search-options {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0 0 10px;
  padding: 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--surface-2);
}

.search-option {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.search-option-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-2);
}

.search-options .segmented {
  display: flex;
}

.search-options .segmented button {
  flex: 1;
  padding: 0 6px;
  font-size: 13px;
}

.search-options select {
  width: 100%;
  cursor: pointer;
}

.search-reset {
  align-self: flex-start;
  background: none;
  border: none;
  padding: 2px 0;
  color: var(--accent-text);
  font-size: 13px;
  cursor: pointer;
}

.search-reset:hover {
  text-decoration: underline;
}

.empty-hint {
  align-items: center;
  justify-content: center;
  gap: 10px;
  color: var(--text-2);
}

.song {
  display: flex;
  flex-direction: row;
  align-items: center;
  min-height: 36px;
  padding: 0 4px 0 8px;
  border-radius: var(--radius);
  color: var(--text);
  cursor: default;
  user-select: none;
  flex-shrink: 0;
  transition: background-color 0.1s;
}

.song:hover {
  background-color: var(--row-hover);
}

.song.selected {
  background-color: var(--accent-soft);
  color: var(--accent-text);
  font-weight: 600;
}

.song .song-title-container {
  cursor: pointer;
}

.song-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 6px 0;
  cursor: pointer;
}

.song-main .tag-chips {
  padding-left: 2px;
}

.song.selected .tag-chip {
  background: var(--surface);
  font-weight: 500;
}

#songs h2 .list-mode[aria-pressed='true'] {
  background-color: var(--accent-soft);
  color: var(--accent-text);
}

/* A song in another library, found by searching all libraries: viewable, but not added to this set. */
.song .song-library {
  flex-shrink: 1;
  min-width: 0;
  max-width: 45%;
  margin-left: 6px;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--surface-2);
  border: 1px solid var(--border);
  color: var(--text-2);
  font-size: 11px;
  font-weight: 500;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.song .recent {
  padding: 0 6px;
  font-size: 6px;
  color: var(--accent);
  display: inline-flex;
}

.song .add {
  visibility: hidden;
  background: none;
  border: none;
  border-radius: 6px;
  color: var(--text-2);
  width: 28px;
  height: 28px;
  font-size: 13px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.song .add:hover {
  background: var(--hover-bg);
  color: var(--text);
}

.song:hover .add,
.song .add:focus-visible {
  visibility: visible;
}

.song.sortable-ghost {
  opacity: 0.5;
}

@media (max-width: 900px) {
  #songs {
    width: 100%;
    min-width: 0;
  }
  .song {
    min-height: 44px;
    font-size: 15px;
  }
  .song .add {
    visibility: visible;
    width: 40px;
    height: 40px;
    font-size: 17px;
  }
  .search-hint {
    display: none;
  }
}
</style>
