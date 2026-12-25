<script setup lang="ts">
import { computed } from 'vue'
import draggable from 'vuedraggable'
import { songMatches } from '../lib/tags'
import type { SongSummary } from '../lib/types'
import { useAppStore } from '../stores/app'
import { usePreviewStore } from '../stores/preview'
import { useSetStore, type SetEntry } from '../stores/set'
import Icon from './Icon.vue'
import LibrarySelect from './LibrarySelect.vue'
import ScrollTitle from './ScrollTitle.vue'
import TagChips from './TagChips.vue'

const emit = defineEmits<{ preview: []; newSong: [] }>()

const app = useAppStore()
const set = useSetStore()
const preview = usePreviewStore()
// Kept in the store so a tag clicked in the song view can fill it in.
const search = computed({
  get: () => app.songSearch,
  set: (v: string) => (app.songSearch = v),
})
const showTags = computed(() => app.songListMode === 'tags')

// Search matches title, author or tag, whether or not the tags are shown.
const filtered = computed(() => {
  if (!search.value.trim()) return app.songs
  return app.songs.filter((s) => songMatches(s, search.value))
})

function toggleTags() {
  app.songListMode = showTags.value ? 'compact' : 'tags'
}

function searchTag(tag: string) {
  search.value = tag
}

function open(song: SongSummary) {
  preview.show(song.id)
  emit('preview')
}

function addToSet(song: SongSummary) {
  set.add(song)
  app.notify(`Added "${song.title}" to the set`)
}

// Enter in the search box adds the top match, then clears the search for the next one.
function addTopResult(e: KeyboardEvent) {
  if (e.isComposing || !search.value.trim()) return
  const top = filtered.value[0]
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
      <input id="song-searchbox" v-model="search" type="search" placeholder="Search songs" aria-label="Search songs"
        @keydown.enter.exact.prevent="addTopResult"
        @keydown.shift.enter.exact.prevent="previewTopResult"
        @keydown.esc.exact.prevent="search = ''"
      />
      <button v-if="search" class="search-clear" title="Clear search" aria-label="Clear search" @click="clearSearch">
        <Icon name="xmark" />
      </button>
      <kbd v-else class="search-hint" title="Ctrl+K jumps here">Ctrl K</kbd>
    </div>
    <div v-if="app.songsLoading && !app.songs.length" class="object-list"><div class="loader"></div></div>
    <div v-else-if="!app.libraryId" class="object-list empty-hint">
      <p>No library yet.</p>
      <RouterLink class="btn" to="/settings">Add a library</RouterLink>
    </div>
    <draggable
      v-else
      :list="filtered"
      item-key="id"
      tag="ul"
      id="song-list"
      class="object-list"
      :group="{ name: 'songs', pull: 'clone', put: false }"
      :sort="false"
      :clone="toEntry"
      :delay="250"
      :delay-on-touch-only="true"
    >
      <template #item="{ element: song }">
        <li
          class="song"
          :class="{ selected: preview.song?.id === song.id && preview.setUid === null, 'with-tags': showTags && song.tags?.length }"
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
          <button class="add" title="Add to set" aria-label="Add to set" @click.stop="addToSet(song)"><Icon name="plus" /></button>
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
