<script setup lang="ts">
// Slim player under the song toolbar for a song's audio recordings (the browser's own player).
import { computed, ref, watch } from 'vue'
import type { Attachment } from '../lib/types'
import Icon from './Icon.vue'

const props = defineProps<{ files: Attachment[]; urlFor: (a: Attachment) => string }>()
const chosen = ref('')

watch(
  () => props.files.map((f) => f.id).join(),
  () => {
    if (!props.files.some((f) => f.id === chosen.value)) chosen.value = props.files[0]?.id ?? ''
  },
  { immediate: true },
)

const current = computed(() => props.files.find((f) => f.id === chosen.value) ?? null)
const name = (a: Attachment) => a.label || a.filename
</script>

<template>
  <div v-if="current" class="audio-bar">
    <Icon name="headphones" class="audio-bar-icon" />
    <select v-if="files.length > 1" v-model="chosen" class="audio-bar-select" aria-label="Recording">
      <option v-for="f in files" :key="f.id" :value="f.id">{{ name(f) }}</option>
    </select>
    <span v-else class="audio-bar-name" :title="current.filename">{{ name(current) }}</span>
    <audio :key="current.id" class="audio-bar-player" controls preload="metadata" :src="urlFor(current)"></audio>
  </div>
</template>

<style>
.audio-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 4px 10px;
  background: var(--accent-dark);
  color: white;
  font-size: 14px;
}

.audio-bar-name {
  max-width: 30%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.audio-bar-select {
  max-width: 35%;
  border: none;
  border-radius: 2px;
  background: var(--accent);
  color: white;
  padding: 2px;
}

.audio-bar-player {
  flex: 1;
  min-width: 0;
  height: 32px;
}

@media print {
  .audio-bar {
    display: none !important;
  }
}
</style>
