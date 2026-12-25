<script setup lang="ts">
// Import songs and sets into the open library, and export from it. Lives on the Libraries page,
// under the library picker, so it's clear which library it works on.
import { computed, ref, watch } from 'vue'
import { api, saveBlob, type ImportPreview, type ImportResult } from '../lib/api'
import type { ExportFormat, ViewMode } from '../lib/types'
import { useAppStore } from '../stores/app'
import { usePreviewStore } from '../stores/preview'
import Icon from './Icon.vue'
import LibrarySelect from './LibrarySelect.vue'

const app = useAppStore()
const preview = usePreviewStore()
const libraryName = computed(() => app.library?.name || 'this library')

// ---------------------------------------------------------------- import
const files = ref<File[]>([])
const importPreview = ref<ImportPreview | null>(null)
const decisions = ref<Record<string, string>>({})
const importing = ref(false)

function pick(e: Event) {
  const input = e.target as HTMLInputElement
  files.value = [...files.value, ...Array.from(input.files || [])]
  input.value = ''
  analyse()
}

async function analyse() {
  if (!files.value.length) return
  importing.value = true
  try {
    importPreview.value = (await api.importFiles(app.libraryId, files.value, false)) as ImportPreview
    decisions.value = Object.fromEntries(
      importPreview.value.items.map((i) => [i.source, i.existing_id ? 'skip' : 'new']),
    )
  } catch (e) {
    app.fail(e)
  } finally {
    importing.value = false
  }
}

function cancelImport() {
  importPreview.value = null
  files.value = []
}

async function commitImport() {
  importing.value = true
  try {
    const res = (await api.importFiles(app.libraryId, files.value, true, decisions.value)) as ImportResult
    app.notify(`Imported ${res.songs} songs and ${res.sets} sets (${res.skipped} skipped, ${res.errors} errors)`)
    cancelImport()
    preview.forget()
    await app.loadSongs()
  } catch (e) {
    app.fail(e)
  } finally {
    importing.value = false
  }
}

// ---------------------------------------------------------------- export
const selected = ref<Set<string>>(new Set())
const filter = ref('')
const exportFormat = ref<ExportFormat>('opensong')
const exportMode = ref<ViewMode>('chords')
const combine = ref(true)
const exporting = ref(false)

const shown = computed(() => {
  const q = filter.value.trim().toLowerCase()
  return q ? app.songs.filter((s) => s.title.toLowerCase().includes(q)) : app.songs
})

function toggle(id: string) {
  const s = new Set(selected.value)
  if (s.has(id)) s.delete(id)
  else s.add(id)
  selected.value = s
}

function selectAll(on: boolean) {
  selected.value = on ? new Set(shown.value.map((s) => s.id)) : new Set()
}

async function exportSelected(all: boolean) {
  exporting.value = true
  try {
    const items = all ? undefined : app.songs.filter((s) => selected.value.has(s.id)).map((s) => ({ song_id: s.id, key: '' }))
    saveBlob(
      await api.export(app.libraryId, {
        format: exportFormat.value,
        mode: exportMode.value,
        all,
        items,
        combine: combine.value,
        name: all ? app.library?.name || 'Library' : 'Songs',
      }),
    )
  } catch (e) {
    app.fail(e)
  } finally {
    exporting.value = false
  }
}

// A checked import or export belongs to one library; picking another starts over.
watch(
  () => app.libraryId,
  () => {
    cancelImport()
    selected.value = new Set()
  },
)
</script>

<template>
  <section class="import-export">
    <h3 id="import-export">Import / Export</h3>
    <LibrarySelect class="page-library" />

    <template v-if="app.canEdit">
      <h4>Import into {{ libraryName }}</h4>
      <p class="muted">OpenSong song or set files, ChordPro files (.cho, .chordpro, .pro, .crd), or zips of them.</p>
      <div class="row">
        <label class="btn"><Icon name="upload" /> Choose files
          <input type="file" multiple hidden accept=".cho,.chordpro,.chopro,.pro,.crd,.txt,.xml,.zip,*" @change="pick" />
        </label>
        <label class="btn secondary"><Icon name="folderOpen" /> Choose a folder
          <input type="file" multiple hidden webkitdirectory @change="pick" />
        </label>
        <span v-if="importing" class="mini-loader"></span>
      </div>
      <div v-if="importPreview" class="import-preview">
        <p v-if="importPreview.items.length" class="muted import-count">
          {{ importPreview.items.length }} {{ importPreview.items.length === 1 ? 'item' : 'items' }} found
        </p>
        <!-- Scrolls inside its own box, so a big import doesn't push the Import button far down. -->
        <div v-if="importPreview.items.length" class="import-items">
          <table class="data">
            <thead>
              <tr><th>Item</th><th>Format</th><th>Action</th></tr>
            </thead>
            <tbody>
              <tr v-for="item in importPreview.items" :key="item.source">
                <td>{{ item.kind === 'set' ? 'Set: ' : '' }}{{ item.title }}<br /><small class="muted">{{ item.source }}</small></td>
                <td>{{ { chordpro: 'ChordPro', opensong: 'OpenSong', text: 'Text' }[item.format] ?? item.format }}</td>
                <td>
                  <span v-if="item.error" class="error-text">{{ item.error }}</span>
                  <select v-else-if="item.existing_id" v-model="decisions[item.source]" class="text-input">
                    <option value="skip">Exists — skip</option>
                    <option value="overwrite">Exists — replace</option>
                    <option value="new">Exists — keep both</option>
                  </select>
                  <span v-else>New</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="muted">No songs or sets found in those files.</p>
        <div class="row import-actions">
          <button class="btn" :disabled="importing || !importPreview.items.length" @click="commitImport">Import</button>
          <button class="btn secondary" @click="cancelImport">Cancel</button>
        </div>
      </div>
    </template>

    <h4>Export from {{ libraryName }}</h4>
    <div class="row">
      <select v-model="exportFormat" class="text-input">
        <option value="opensong">OpenSong</option>
        <option value="chordpro">ChordPro</option>
        <option value="pdf">PDF</option>
        <option value="html">Web page (HTML)</option>
        <option value="text">Lyrics text</option>
      </select>
      <select v-if="exportFormat === 'pdf' || exportFormat === 'html'" v-model="exportMode" class="text-input">
        <option value="chords">With chords</option>
        <option value="lyrics">Lyrics only</option>
      </select>
      <label v-if="exportFormat === 'pdf' || exportFormat === 'html' || exportFormat === 'text'">
        <input type="checkbox" v-model="combine" /> One file
      </label>
      <button class="btn" :disabled="exporting || !selected.size" @click="exportSelected(false)">
        Export {{ selected.size }} selected
      </button>
      <button class="btn secondary" :disabled="exporting" @click="exportSelected(true)">Export whole library</button>
      <span v-if="exporting" class="mini-loader"></span>
    </div>
    <div class="row" style="margin: 10px 0 6px">
      <input v-model="filter" class="text-input" type="search" placeholder="Filter songs" />
      <button class="btn secondary" @click="selectAll(true)">Select all</button>
      <button class="btn secondary" @click="selectAll(false)">Clear</button>
    </div>
    <ul class="object-list export-list">
      <li v-for="s in shown" :key="s.id">
        <label><input type="checkbox" :checked="selected.has(s.id)" @change="toggle(s.id)" /> {{ s.title }}</label>
      </li>
    </ul>
  </section>
</template>

<style>
.import-export h4 {
  font-size: 14px;
  font-weight: 600;
  margin: 18px 0 8px;
}

.import-export .page-library {
  margin-bottom: 4px;
}

.import-preview {
  margin-top: 12px;
}

.import-count {
  margin: 0 0 6px;
  font-size: 13px;
}

/* The found items scroll in their own box, so the Import button stays close by. */
.import-items {
  max-height: min(360px, 50vh);
  overflow-y: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius);
}

.import-items thead th {
  position: sticky;
  top: 0;
  z-index: 1;
  background: var(--surface);
}

.import-items tr:last-child td {
  border-bottom: 0;
}

.import-actions {
  margin-top: 10px;
}

.export-list {
  max-height: 320px;
  min-height: 120px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 4px;
}

.export-list li {
  padding: 6px 8px;
  border-radius: 6px;
  color: var(--text);
}

.export-list li:hover {
  background: var(--row-hover);
}

.export-list label {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
}

label.btn {
  cursor: pointer;
}
</style>
