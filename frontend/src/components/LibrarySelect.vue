<script setup lang="ts">
// Which library a page works on. Shown only where a page works on one library (Songs, Reports,
// Import / Export on the Libraries page, who can use a library), and only when there's more than one.
import { useAppStore } from '../stores/app'

const app = useAppStore()
</script>

<template>
  <label v-if="app.libraries.length > 1" class="library-select">
    <span class="library-select-label">Library</span>
    <select v-model="app.libraryId" class="text-input" aria-label="Library">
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
