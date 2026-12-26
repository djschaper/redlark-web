<script setup lang="ts">
// Which library a page works on. Shown only where a page works on one library (Songs, Reports,
// Import / Export on the Libraries page, who can use a library), and only when there's more than one.
// With allowAll (the Songs panel), it also offers "All libraries", which lists every library's songs
// while the set and new songs stay in the library picked last.
import { computed } from 'vue'
import { ALL_LIBRARIES } from '../lib/search'
import { useAppStore } from '../stores/app'

const props = defineProps<{ allowAll?: boolean }>()
const app = useAppStore()

const value = computed({
  get: () => (props.allowAll && app.songsFromAll ? ALL_LIBRARIES : app.libraryId),
  set: (v: string) => {
    if (v === ALL_LIBRARIES) {
      app.songsFromAll = true
      return
    }
    app.songsFromAll = false
    app.libraryId = v
  },
})
</script>

<template>
  <label v-if="app.libraries.length > 1" class="library-select">
    <span class="library-select-label">Library</span>
    <select v-model="value" class="text-input" aria-label="Library">
      <option v-if="allowAll" :value="ALL_LIBRARIES">All libraries</option>
      <option v-for="lib in app.libraries" :key="lib.id" :value="lib.id">{{ lib.name }}</option>
    </select>
  </label>
</template>

<style>
.library-select {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.library-select-label {
  font-size: 13px;
  color: var(--text-2);
  flex-shrink: 0;
}

.library-select select {
  flex: 1;
  min-width: 0;
  max-width: 320px;
  cursor: pointer;
}
</style>
