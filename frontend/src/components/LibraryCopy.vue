<script setup lang="ts">
// Copy a library into another organization you run: its songs, sets and song files become a new
// library there that you own. Shown on the Libraries page to library owners who are an admin or
// owner of another organization. Who can use the library, set rosters and "All libraries" sets
// stay behind (see backend/redlark/library_copy.py).
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../lib/api'
import type { LibraryCopied, LibraryInfo } from '../lib/types'
import { useAppStore } from '../stores/app'
import { useSetStore } from '../stores/set'

const props = defineProps<{ lib: LibraryInfo }>()
const app = useAppStore()
const set = useSetStore()
const router = useRouter()

// Organizations it can go to: ones you belong to as an admin or owner, other than its own.
const targets = computed(() =>
  app.orgs.filter(
    (o) => o.member !== false && o.id !== props.lib.org_id && (o.role === 'admin' || o.role === 'owner'),
  ),
)

const open = ref(false)
const to = ref('')
const name = ref('')
const busy = ref(false)
const done = ref<LibraryCopied | null>(null)

function toggle() {
  open.value = !open.value
  done.value = null
  if (open.value) {
    to.value = targets.value.length === 1 ? (targets.value[0]?.id ?? '') : ''
    name.value = props.lib.name
  }
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

async function copy() {
  if (!to.value || busy.value) return
  busy.value = true
  try {
    done.value = await api.copyLibrary(props.lib.id, { org_id: to.value, name: name.value.trim() })
    await app.loadLibraries()
  } catch (e) {
    app.fail(e)
  } finally {
    busy.value = false
  }
}

const summary = computed(() => {
  const d = done.value
  if (!d) return ''
  const parts = [plural(d.songs, 'song'), plural(d.sets, 'set')]
  if (d.files) parts.push(plural(d.files, 'file'))
  return `Copied into ${d.org_name} as "${d.name}": ${parts.join(', ')}.`
})

const missingText = computed(() => {
  const n = done.value?.missing_files ?? 0
  if (!n) return ''
  return `${plural(n, 'file')} couldn't be found on the server, so ${n === 1 ? "it wasn't" : "they weren't"} copied.`
})

async function goThere() {
  const d = done.value
  if (!d) return
  // The Set panel holds songs from this organization, so it starts empty in the other one.
  if (set.dirty && set.entries.length) {
    if (!confirm("Switching organizations clears the set you haven't saved. Switch anyway?")) return
  }
  set.clear()
  // Picked first, so switching to the organization opens the copy.
  app.libraryId = d.id
  await app.switchOrg(d.org_id)
  router.push('/')
}
</script>

<template>
  <div v-if="targets.length" class="library-copy">
    <button class="btn secondary small" :aria-expanded="open" @click="toggle">Copy to another organization</button>
    <div v-if="open" class="library-copy-form">
      <template v-if="!done">
        <p class="muted">
          Makes a new library there with this one's songs, sets and files, and you as its owner. Who can use it and
          set rosters stay here. Changes to one library won't change the other.
        </p>
        <div class="row">
          <select v-model="to" class="text-input" :aria-label="`Organization to copy ${lib.name} into`">
            <option value="" disabled>Pick an organization</option>
            <option v-for="o in targets" :key="o.id" :value="o.id">{{ o.name }}</option>
          </select>
          <input
            v-model="name"
            class="text-input"
            maxlength="255"
            :placeholder="lib.name"
            :aria-label="`Name for the copy of ${lib.name}`"
          />
          <button class="btn" :disabled="busy || !to" @click="copy">
            <span v-if="busy" class="mini-loader"></span> {{ busy ? 'Copying…' : 'Copy' }}
          </button>
        </div>
      </template>
      <template v-else>
        <p class="library-copy-done">{{ summary }}</p>
        <p v-if="missingText" class="muted">{{ missingText }}</p>
        <div class="row">
          <button class="btn secondary small" @click="goThere">Open it in {{ done?.org_name }}</button>
          <button class="btn secondary small" @click="toggle">Close</button>
        </div>
      </template>
    </div>
  </div>
</template>

<style>
.library-copy {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 8px;
}

.library-copy-form {
  align-self: stretch;
}

.library-copy-form p {
  margin: 0 0 8px;
  font-size: 13px;
  line-height: 1.45;
}

.library-copy-form .row {
  flex-wrap: wrap;
}

.library-copy-form .text-input {
  flex: 1 1 180px;
  min-width: 0;
}

.library-copy-form p.library-copy-done {
  font-size: 14px;
}
</style>
