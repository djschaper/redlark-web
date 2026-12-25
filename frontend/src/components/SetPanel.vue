<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import draggable from 'vuedraggable'
import { api, printHtml, saveBlob } from '../lib/api'
import { ALL_KEYS, isValidKey, keyOptions } from '../lib/chords'
import { dateBesideName, formatSetDate } from '../lib/setName'
import type { ExportFormat, SetSummary, ViewMode } from '../lib/types'
import { useAppStore } from '../stores/app'
import { usePreviewStore } from '../stores/preview'
import { useSetStore, type SetEntry } from '../stores/set'
import Icon from './Icon.vue'
import ScrollTitle from './ScrollTitle.vue'

const props = defineProps<{ showOpen?: boolean }>()
const emit = defineEmits<{ preview: [] }>()

const app = useAppStore()
const set = useSetStore()
const preview = usePreviewStore()

const opening = ref(!!props.showOpen)
const sets = ref<SetSummary[]>([])
const setsLoading = ref(false)
const setFilter = ref('')
const exportOpen = ref(false)
const busy = ref(false)

// Also on first load of /sets, once the library is known (the list used to stay empty until a click).
watch(
  () => [props.showOpen, app.libraryId] as const,
  ([open, lib]) => open && lib && showSets(),
  { immediate: true },
)

const filteredSets = computed(() => {
  const q = setFilter.value.trim().toLowerCase()
  if (!q) return sets.value
  const matches = (s: SetSummary) => {
    if (s.name.toLowerCase().includes(q)) return true
    return s.date ? s.date.includes(q) || formatSetDate(s.date).toLowerCase().includes(q) : false
  }
  return sets.value.filter(matches)
})

async function showSets() {
  opening.value = true
  setsLoading.value = true
  try {
    sets.value = await api.sets(app.libraryId)
  } catch (e) {
    app.fail(e)
  } finally {
    setsLoading.value = false
  }
}

async function loadSet(s: SetSummary) {
  if (set.dirty && set.entries.length && !confirm('Discard unsaved changes to the current set?')) return
  try {
    await set.open(s.id)
    opening.value = false
  } catch (e) {
    app.fail(e)
  }
}

// Ctrl/Cmd+S saves the set (same rules as the save button); with no date yet, jump to the date box.
const dateInput = ref<HTMLInputElement | null>(null)
function onSaveShortcut(e: KeyboardEvent) {
  if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey || e.key.toLowerCase() !== 's') return
  e.preventDefault()
  if (!app.canEdit || set.saving) return
  if (set.dirty && set.entries.length && !set.date) {
    dateInput.value?.focus()
    app.notify("Pick the set's date to save it")
    return
  }
  if (set.canSave) set.save()
}
onMounted(() => document.addEventListener('keydown', onSaveShortcut))
onBeforeUnmount(() => document.removeEventListener('keydown', onSaveShortcut))

function newSet() {
  if (set.dirty && set.entries.length && !confirm('Discard unsaved changes to the current set?')) return
  set.clear()
}

function previewEntry(e: SetEntry) {
  set.selectedUid = e.uid
  preview.show(e.songId, { key: e.key, setUid: e.uid })
  emit('preview')
}

function onKey(e: SetEntry, k: string) {
  set.setKey(e.uid, k)
  if (preview.setUid === e.uid) preview.key = k
}

function keysFor(e: SetEntry) {
  return isValidKey(e.key) ? keyOptions(e.key) : ALL_KEYS
}

const setName = computed(() => set.saveName || 'Full Set')

// The save button says what's missing when only the date is.
const saveTitle = computed(() =>
  set.dirty && set.entries.length && !set.date ? "Pick the set's date to save it" : 'Save set (Ctrl+S)',
)

// A name cleared out goes back to the date it defaults to.
function onNameBlur() {
  if (!set.name.trim() && set.date) set.name = set.date
}

async function doExport(format: ExportFormat, mode: ViewMode = app.view) {
  exportOpen.value = false
  busy.value = true
  try {
    const file = await api.export(app.libraryId, {
      format,
      mode,
      items: set.items(),
      name: setName.value,
      numbered: true,
      combine: true,
    })
    saveBlob(file)
  } catch (e) {
    app.fail(e)
  } finally {
    busy.value = false
  }
}

async function doPrint() {
  busy.value = true
  try {
    const html = await api.exportText(app.libraryId, {
      format: 'html',
      mode: app.view,
      items: set.items(),
      name: setName.value,
      combine: true,
      print_layout: true,
    })
    printHtml(html)
  } catch (e) {
    app.fail(e)
  } finally {
    busy.value = false
  }
}

// Copy an Order / Song / Key table with YouTube links (v1 copySetSongTable). Last song is "R".
async function copyTable() {
  busy.value = true
  try {
    const rows: string[] = []
    const plain: string[] = ['Order\tSong\tKey']
    for (let i = 0; i < set.entries.length; i++) {
      const e = set.entries[i]
      const song = await preview.fetchSong(e.songId)
      const order = i === set.entries.length - 1 ? 'R' : String(i + 1)
      const esc = (t: string) => t.replace(/&/g, '&amp;').replace(/</g, '&lt;')
      rows.push(
        `<tr style="background:${i % 2 ? '#e9f7ff' : 'white'}"><td style="padding:3px 10px;text-align:center">${order}</td>` +
          `<td style="padding:3px 10px"><a href="${esc(song.youtube_url)}" style="color:#185c81">${esc(e.title)}</a></td>` +
          `<td style="padding:3px 10px;text-align:center">${esc(e.key)}</td></tr>`,
      )
      plain.push(`${order}\t${e.title}\t${e.key}`)
    }
    const th = 'style="background:#417b9b;color:white;padding:3px 10px;border:1px solid white"'
    const html =
      `<table style="border-collapse:collapse;font-size:small;color:black"><tr><th ${th}>Order</th><th ${th}>Song</th><th ${th}>Key</th></tr>` +
      rows.join('') +
      '</table>'
    if (navigator.clipboard && 'write' in navigator.clipboard && typeof ClipboardItem !== 'undefined') {
      await navigator.clipboard.write([
        new ClipboardItem({
          'text/html': new Blob([html], { type: 'text/html' }),
          'text/plain': new Blob([plain.join('\n')], { type: 'text/plain' }),
        }),
      ])
    } else {
      await navigator.clipboard.writeText(plain.join('\n'))
    }
    app.notify('Set table copied')
  } catch (e) {
    app.fail(e)
  } finally {
    busy.value = false
  }
}

function onChange() {
  set.dirty = true
}
</script>

<template>
  <div id="set" class="panel">
    <h2>
      Set
      <span v-if="set.dirty && set.entries.length" class="chip warn">Unsaved</span>
      <span v-if="busy" class="mini-loader"></span>
      <span class="spacer"></span>
      <button class="dark-button" title="Open a set" aria-label="Open a set" @click="showSets"><Icon name="folderOpen" /></button>
      <button class="dark-button" title="New set" aria-label="New set" @click="newSet"><Icon name="fileMedical" /></button>
    </h2>
    <div class="slider" :class="{ opening }">
      <div class="slide" id="edit-set-view">
        <div class="toolbar" id="edit-set-tools">
          <input id="set-date" ref="dateInput" class="text-input" type="date" :value="set.date" title="The set's date"
            aria-label="Set date" required @input="set.setDate(($event.target as HTMLInputElement).value)" />
          <input id="set-name" v-model="set.name" class="text-input" type="text" :placeholder="set.date || 'Unsaved set'"
            title="Set name: the date unless you change it" aria-label="Set name" @input="set.dirty = true" @blur="onNameBlur" />
          <button
            class="btn"
            :title="saveTitle"
            :disabled="!set.canSave || set.saving || !app.canEdit"
            @click="set.save()"
          >
            Save
          </button>
        </div>
        <draggable
          v-model="set.entries"
          item-key="uid"
          tag="ul"
          id="set-song-list"
          class="object-list"
          :group="{ name: 'songs', pull: false, put: true }"
          handle=".grip"
          :animation="150"
          @change="onChange"
        >
          <template #item="{ element: e, index }">
            <li class="song" :class="{ selected: set.selectedUid === e.uid }">
              <span class="grip" title="Drag to reorder"><Icon name="grip" /></span>
              <span class="set-num">{{ index + 1 }}</span>
              <ScrollTitle class="song-title-container" :text="e.title" @click="previewEntry(e)" />
              <select
                class="key"
                :class="{ unset: !isValidKey(e.key) }"
                :value="isValidKey(e.key) ? e.key : ''"
                title="Key"
                aria-label="Key"
                @change="onKey(e, ($event.target as HTMLSelectElement).value)"
              >
                <option value="" disabled>-</option>
                <option v-for="k in keysFor(e)" :key="k" :value="k">{{ k }}</option>
              </select>
              <button class="remove" title="Remove from set" aria-label="Remove from set" @click="set.remove(e.uid)">
                <Icon name="xmark" />
              </button>
            </li>
          </template>
          <template #footer>
            <li v-if="!set.entries.length" class="drop-hint">Drag songs here, or tap + on a song</li>
          </template>
        </draggable>
        <div class="toolbar" id="export-set-tools">
          <button class="dark-button" title="Print set" aria-label="Print set" :disabled="!set.canExport || busy" @click="doPrint">
            <Icon name="print" />
          </button>
          <button class="dark-button" title="Copy set table" aria-label="Copy set table" :disabled="!set.canExport || busy" @click="copyTable">
            <Icon name="copy" />
          </button>
          <span class="spacer"></span>
          <button class="btn secondary small" title="Save set as PDF" :disabled="!set.canExport || busy" @click="doExport('pdf')">
            Save PDF
          </button>
          <span class="export-menu">
            <button class="btn secondary small" title="More exports…" :aria-expanded="exportOpen" :disabled="!set.canExport || busy" @click="exportOpen = !exportOpen">
              Export <Icon name="chevronDown" />
            </button>
            <div v-if="exportOpen" class="menu-popover up" @mouseleave="exportOpen = false">
              <button @click="doExport('pdf', 'chords')"><Icon name="filePdf" /> PDF with chords</button>
              <button @click="doExport('pdf', 'lyrics')"><Icon name="filePdf" /> PDF lyrics only</button>
              <button @click="doExport('html')"><Icon name="fileCode" /> Web page (HTML)</button>
              <button @click="doExport('text')"><Icon name="fileLines" /> Lyrics text file</button>
              <button @click="doExport('chordpro')"><Icon name="download" /> ChordPro files (zip)</button>
              <button @click="doExport('opensong')"><Icon name="download" /> OpenSong set (zip)</button>
            </div>
          </span>
        </div>
      </div>

      <div class="slide" id="open-set-view">
        <div class="toolbar">
          <button class="dark-button" title="Back" aria-label="Back to the set" @click="opening = false"><Icon name="arrowLeft" /></button>
          <input v-model="setFilter" class="set-filter text-input" type="search" placeholder="Find a set" aria-label="Find a set" />
        </div>
        <ul id="set-list" class="object-list">
          <div v-if="setsLoading" class="loader"></div>
          <li v-for="s in filteredSets" :key="s.id" class="set" @click="loadSet(s)">
            <ScrollTitle :text="s.name" />
            <span v-if="s.date && dateBesideName(s.name, s.date)" class="set-date">{{ formatSetDate(s.date) }}</span>
          </li>
          <li v-if="!setsLoading && !filteredSets.length" class="drop-hint">No sets</li>
        </ul>
      </div>
    </div>
  </div>
</template>

<style>
#set {
  flex: 1;
  min-height: 200px;
}

.slider {
  flex: 1;
  min-height: 0;
  display: flex;
  width: calc(200% + 20px);
  gap: 20px;
  transition: transform 0.25s ease;
}

.slider.opening {
  transform: translateX(calc(-50% - 10px));
}

@media (prefers-reduced-motion: reduce) {
  .slider {
    transition: none;
  }
}

.slide {
  width: calc(50% - 10px);
  display: flex;
  flex-direction: column;
  min-height: 0;
}

#set-name,
.set-filter {
  flex-grow: 1;
  min-width: 0;
  font-weight: 500;
}

/* In a narrow Set panel (beside the song list on a computer) the name gets a row of its own. */
#edit-set-view {
  container-type: inline-size;
}

#edit-set-tools {
  flex-wrap: wrap;
}

#edit-set-tools #set-name {
  flex: 1 1 0; /* shrinks before anything wraps, unless the panel is narrow (below) */
}

@container (max-width: 320px) {
  #edit-set-tools #set-date {
    flex-grow: 1;
  }
  #edit-set-tools #set-name {
    order: 3;
    flex-basis: 100%;
  }
}

#set-date {
  flex-shrink: 0;
  width: 9.5em;
  padding-right: 6px;
  font-variant-numeric: tabular-nums;
}

#set-date:invalid {
  color: var(--text-2);
}

.set-date {
  flex-shrink: 0;
  align-self: center;
  margin-left: 8px;
  color: var(--text-2);
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

#set-song-list {
  padding-bottom: 24px;
}

#set-song-list .song {
  padding: 0 2px 0 0;
}

.grip {
  color: var(--text-3);
  padding: 0 2px 0 4px;
  cursor: grab;
  display: inline-flex;
  font-size: 13px;
  touch-action: none;
}

.set-num {
  width: 20px;
  flex-shrink: 0;
  text-align: right;
  padding-right: 4px;
  color: var(--text-2);
  font-size: 12px;
  font-weight: 400;
  font-variant-numeric: tabular-nums;
}

select.key {
  font-weight: 600;
  font-size: 13px;
  color: var(--accent-text);
  background: var(--accent-soft);
  border: none;
  border-radius: 6px;
  height: 26px;
  padding: 0 6px;
  margin-left: 4px;
  cursor: pointer;
  appearance: none;
  text-align: center;
  min-width: 2.6em;
}

select.key:hover {
  filter: brightness(0.96);
}

select.key.unset {
  color: var(--text-2);
  background: var(--bg);
}

select.key option {
  color: #17202b;
  background: #ffffff;
}

.song .remove {
  visibility: hidden;
  width: 28px;
  height: 28px;
  margin-left: 2px;
  background: none;
  border: none;
  border-radius: 6px;
  color: var(--text-2);
  font-size: 13px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.song .remove:hover {
  background: var(--hover-bg);
  color: var(--danger-text);
}

#set-song-list .song:hover .remove,
.song .remove:focus-visible {
  visibility: visible;
}

.drop-hint {
  color: var(--text-2);
  text-align: center;
  padding: 20px 8px;
  margin: 4px 0;
  list-style: none;
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius);
}

#export-set-tools {
  margin: 8px -12px -12px;
  padding: 8px 12px;
  width: auto;
  border-top: 1px solid var(--border);
}

#export-set-tools .btn .icon {
  font-size: 11px;
}

.menu-popover.up {
  right: 0;
}

.set {
  min-height: 38px;
  padding: 0 8px;
  border-radius: var(--radius);
  color: var(--text);
  cursor: pointer;
  display: flex;
  flex-shrink: 0;
}

.set:hover {
  background-color: var(--row-hover);
}

@media (max-width: 900px) {
  #set-song-list .song {
    min-height: 48px;
  }
  #set-song-list .song .remove {
    visibility: visible;
    width: 40px;
    height: 40px;
    font-size: 17px;
  }
  .grip {
    font-size: 17px;
    padding: 8px 6px;
  }
  select.key {
    height: 34px;
    font-size: 15px;
  }
  .set {
    min-height: 48px;
  }
}
</style>
