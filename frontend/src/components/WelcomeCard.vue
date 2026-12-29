<script setup lang="ts">
// The welcome above the song list while a new library holds only its sample song (lib/welcome.ts).
import { computed, ref } from 'vue'
import { closeWelcome, closedWelcomes, showWelcome } from '../lib/welcome'
import { useAppStore } from '../stores/app'
import Icon from './Icon.vue'

const app = useAppStore()
const closed = ref(closedWelcomes())
const shown = computed(() => showWelcome(app.libraryId, app.songs, closed.value))

function close() {
  if (!app.libraryId) return
  closeWelcome(app.libraryId)
  closed.value = closedWelcomes()
}
</script>

<template>
  <section v-if="shown" id="welcome-card" class="welcome-card" aria-labelledby="welcome-title">
    <div class="welcome-head">
      <h3 id="welcome-title">Welcome to Redlark</h3>
      <button class="dark-button welcome-close" title="Close" aria-label="Close the welcome" @click="close">
        <Icon name="xmark" />
      </button>
    </div>
    <p>
      Amazing Grace is here as a sample. Open it to see the chords and change the key, or add it to a set.
      Delete it whenever you like.
    </p>
    <div v-if="app.canEdit" class="welcome-actions">
      <RouterLink class="btn small" :to="{ path: '/libraries', hash: '#import-export' }">
        <Icon name="upload" /> Import your songs
      </RouterLink>
      <span class="welcome-formats">OpenSong and ChordPro files, or zips of them</span>
    </div>
  </section>
</template>

<style>
.welcome-card {
  margin: 4px 6px 8px;
  padding: 10px 10px 12px 12px;
  border: 1px solid var(--border);
  border-left: 3px solid var(--accent);
  border-radius: var(--radius);
  background-color: var(--surface);
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.welcome-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.welcome-card h3 {
  margin: 0;
  font-size: 15px;
}

.welcome-card p {
  margin: 0;
  color: var(--text-2);
  font-size: 13px;
  line-height: 1.45;
}

.welcome-close {
  width: 28px;
  height: 28px;
  font-size: 14px;
}

.welcome-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 10px;
  margin-top: 2px;
}

.welcome-formats {
  color: var(--text-2);
  font-size: 12px;
}
</style>
