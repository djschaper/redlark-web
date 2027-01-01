<script setup lang="ts">
// Libraries: rename or delete one (owners and admins), pick the one that opens first, choose what this
// device keeps of each for use with no signal and where (the browser, or a folder the user picks),
// and import into or export from one.
import { computed, nextTick, onMounted, reactive, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import ImportExport from '../components/ImportExport.vue'
import LibraryCopy from '../components/LibraryCopy.vue'
import LibraryDelete from '../components/LibraryDelete.vue'
import StorageFolder from '../components/StorageFolder.vue'
import { api } from '../lib/api'
import { installDialogOpen, installed } from '../lib/install'
import { formatBytes } from '../lib/offline'
import type { LibraryInfo } from '../lib/types'
import { useAppStore } from '../stores/app'
import { useOfflineStore, type OfflineMode } from '../stores/offline'

const app = useAppStore()
const router = useRouter()
const route = useRoute()

// /libraries#import-export (from the welcome on a new library) opens at Import / Export, once the
// libraries are in and that part is on the page.
watch(
  () => [route.hash, app.libraries.length] as const,
  async ([hash, count]) => {
    if (hash !== '#import-export' || !count) return
    await nextTick()
    document.getElementById('import-export')?.scrollIntoView({ block: 'start' })
  },
  { immediate: true },
)
const offline = useOfflineStore()
const showOffline = computed(() => !app.isLocal && offline.supported)

// Name boxes, one per library, starting from the current names.
const names = reactive<Record<string, string>>({})
const nameFor = (lib: LibraryInfo) => names[lib.id] ?? lib.name
const renamed = (lib: LibraryInfo) => nameFor(lib).trim() !== lib.name && !!nameFor(lib).trim()

async function rename(lib: LibraryInfo) {
  const name = nameFor(lib).trim()
  try {
    await api.updateLibrary(lib.id, { name })
    await app.loadLibraries()
    delete names[lib.id]
    app.notify(`Renamed to "${name}"`)
  } catch (e) {
    app.fail(e)
  }
}

const ROLE_TEXT: Record<LibraryInfo['role'], string> = { owner: 'Owner', editor: 'Editor', viewer: 'Viewer' }

// The library that opens first: one chosen here, else the one used last.
const defaultId = computed(() => app.defaultLibraryId)
function setDefault(id: string) {
  app.defaultLibraryId = id
}

const MODES: { value: OfflineMode; label: string }[] = [
  { value: 'off', label: 'Off' },
  { value: 'sheets', label: 'Songs and sheet music' },
  { value: 'all', label: 'Also recordings' },
]
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`
function savedText(id: string): string {
  if (offline.libraryMode(id) === 'off') return 'Nothing kept on this device'
  const s = offline.saved?.libraries.find((l) => l.id === id)
  if (!s) return offline.saving ? 'Saving…' : 'Not saved yet'
  const parts = [plural(s.songs, 'song'), plural(s.sets, 'set')]
  if (s.files) parts.push(plural(s.files, 'file'))
  return `On this device: ${parts.join(' · ')}`
}

const savedAt = computed(() => (offline.saved ? new Date(offline.saved.at).toLocaleString() : ''))
const storageText = computed(() =>
  offline.storage && offline.storage.usage ? `Redlark uses ${formatBytes(offline.storage.usage)} on this device.` : '',
)
// Who can use a library is on its own page, which works on the open library.
function openAccess(id: string) {
  app.libraryId = id
  router.push('/library')
}

const openInstall = () => (installDialogOpen.value = true)

async function clearOffline() {
  if (!confirm('Remove the songs, sets and files saved on this device? Redlark saves them again next time it has signal.')) return
  await offline.clear()
  app.notify('Removed from this device')
}

onMounted(() => offline.loadStorage())
</script>

<template>
  <div class="form-page">
    <div class="panel">
      <h2>Libraries</h2>
      <p class="muted libraries-intro">
        Each library has its own songs and sets.
        <template v-if="showOffline">
          Choose what this device keeps of each one, so it opens with no signal.
        </template>
      </p>

      <p v-if="!app.libraries.length" class="muted">You don't have a library yet.</p>

      <section v-for="lib in app.libraries" :key="lib.id" class="library-card">
        <div class="library-head">
          <template v-if="lib.role === 'owner'">
            <input
              class="text-input library-name"
              :value="nameFor(lib)"
              :aria-label="`Name of ${lib.name}`"
              @input="names[lib.id] = ($event.target as HTMLInputElement).value"
              @keydown.enter="renamed(lib) && rename(lib)"
            />
            <button v-if="renamed(lib)" class="btn small" @click="rename(lib)">Rename</button>
          </template>
          <h3 v-else class="library-title">{{ lib.name }}</h3>
          <span class="chip">{{ ROLE_TEXT[lib.role] ?? lib.role }}</span>
        </div>
        <div v-if="lib.org_name" class="muted library-org">{{ lib.org_name }}</div>
        <a v-if="!app.isLocal" href="/library" class="library-access" @click.prevent="openAccess(lib.id)">Who can use it</a>
        <LibraryCopy v-if="!app.isLocal && lib.role === 'owner'" :lib="lib" />
        <LibraryDelete v-if="!app.isLocal && lib.role === 'owner'" :lib="lib" />

        <label v-if="app.libraries.length > 1" class="row library-default">
          <input type="radio" name="default-library" :checked="defaultId === lib.id" @change="setDefault(lib.id)" />
          Open this library first
        </label>

        <div v-if="showOffline" class="field library-offline">
          <span class="label" :id="`offline-label-${lib.id}`">Keep on this device</span>
          <div class="segmented" role="group" :aria-labelledby="`offline-label-${lib.id}`">
            <button
              v-for="m in MODES"
              :key="m.value"
              type="button"
              :aria-pressed="offline.libraryMode(lib.id) === m.value"
              @click="offline.setLibraryMode(lib.id, m.value)"
            >
              {{ m.label }}
            </button>
          </div>
          <small class="muted">{{ savedText(lib.id) }}</small>
        </div>
      </section>

      <label v-if="app.libraries.length > 1" class="row library-default">
        <input type="radio" name="default-library" :checked="!defaultId" @change="setDefault('')" />
        Open the library I used last
      </label>

      <template v-if="showOffline">
        <h3>This device</h3>
        <StorageFolder />
        <p class="muted">
          Songs, sets and sheet music are saved whenever Redlark has signal. Recordings can be large, so they're
          only kept for libraries set to <b>Also recordings</b>.
          <template v-if="!installed">
            <a href="#" @click.prevent="openInstall">Install the app</a> to open your libraries from your home screen.
          </template>
        </p>
        <div class="row">
          <button class="btn secondary small" :disabled="offline.saving || !offline.online" @click="offline.refresh(true)">
            <span v-if="offline.saving" class="mini-loader"></span> {{ offline.saving ? 'Saving…' : 'Save now' }}
          </button>
          <button
            v-if="offline.folderState === 'none'"
            class="btn secondary small"
            :disabled="offline.saving || !offline.saved"
            @click="clearOffline"
          >
            Remove from this device
          </button>
        </div>
        <small class="muted">
          <template v-if="savedAt">Last saved {{ savedAt }}. </template>
          <template v-if="offline.folderState === 'none'">{{ storageText }}</template>
        </small>
        <p v-if="offline.lastError" class="error-text"><small>{{ offline.lastError }}</small></p>
      </template>

      <ImportExport v-if="app.libraries.length" />

    </div>
  </div>
</template>

<style>
.libraries-intro {
  margin: 0 0 16px;
  line-height: 1.45;
}

.library-card {
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 14px 16px;
  margin-bottom: 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.library-head {
  display: flex;
  align-items: center;
  gap: 8px;
}

.library-name {
  flex: 1;
  min-width: 0;
  font-weight: 600;
}

.form-page h3.library-title {
  flex: 1;
  margin: 0;
  padding: 0;
  border: 0;
}

.library-org {
  font-size: 13px;
  margin-top: -6px;
}

.library-access {
  font-size: 13px;
  font-weight: 500;
  color: var(--accent-text);
  align-self: flex-start;
}

.library-access:hover {
  text-decoration: underline;
}

.library-default {
  cursor: pointer;
}

.library-offline {
  margin-bottom: 0;
}

.library-offline .segmented {
  flex-wrap: wrap;
}
</style>
