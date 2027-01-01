<script setup lang="ts">
// Delete a library for everyone (hosted app), shown on the Libraries page to its owners (and its
// organization's admins and owners). Its name is typed again first, as for deleting an organization.
// Its songs, sets and song files go; copies made into other organizations keep their own. Songs of
// it in the organization's "All libraries" sets stay there by name only.
import { ref } from 'vue'
import Icon from './Icon.vue'
import { api } from '../lib/api'
import type { LibraryInfo } from '../lib/types'
import { useAppStore } from '../stores/app'
import { useOfflineStore } from '../stores/offline'
import { useSetStore } from '../stores/set'

const props = defineProps<{ lib: LibraryInfo }>()
const app = useAppStore()
const set = useSetStore()
const offline = useOfflineStore()

const open = ref(false)
const typed = ref('')
const busy = ref(false)

const matches = () => typed.value.trim().toLowerCase() === props.lib.name.trim().toLowerCase()

function toggle() {
  open.value = !open.value
  typed.value = ''
}

async function remove() {
  const lib = props.lib
  if (!matches() || busy.value) return
  if (!confirm(`Delete ${lib.name} and all of its songs, sets and files for everyone? This can't be undone.`)) return
  busy.value = true
  try {
    await api.deleteLibrary(lib.id, typed.value.trim())
    // The Set panel can't save into a library that's gone, or keep songs from it.
    if ((app.libraryId === lib.id && !app.setsShared) || set.entries.some((e) => (e.libraryId || app.libraryId) === lib.id)) {
      set.clear()
    }
    if (app.defaultLibraryId === lib.id) app.defaultLibraryId = ''
    open.value = false
    typed.value = ''
    await app.loadLibraries()
    app.notify(`Deleted ${lib.name}`)
    // Take it off this device (the browser's copy, or its folder in the storage folder) now.
    if (offline.supported) offline.refresh(true)
  } catch (e) {
    app.fail(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="library-delete">
    <button class="btn secondary small danger-text" :aria-expanded="open" @click="toggle">
      <Icon name="trash" /> Delete
    </button>
    <div v-if="open" class="library-delete-form">
      <p class="muted">
        This removes its songs, sets and files for everyone who uses it, on the server and on their devices. Songs from it
        in sets made with All libraries stay there by name only. Type its name to delete it.
      </p>
      <div class="row">
        <input
          v-model="typed"
          class="text-input"
          :placeholder="lib.name"
          :aria-label="`Type ${lib.name} to delete it`"
          @keydown.enter="remove"
        />
        <button class="btn danger" :disabled="busy || !matches()" @click="remove">
          <span v-if="busy" class="mini-loader"></span> Delete {{ lib.name }}
        </button>
      </div>
    </div>
  </div>
</template>

<style>
.library-delete {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}

.library-delete .danger-text {
  color: var(--danger-text);
}

.library-delete-form {
  align-self: stretch;
}

.library-delete-form p {
  margin: 0 0 8px;
  font-size: 13px;
  line-height: 1.45;
}

.library-delete-form .row {
  flex-wrap: wrap;
}

.library-delete-form .text-input {
  flex: 1 1 180px;
  min-width: 0;
}
</style>
