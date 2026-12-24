<script setup lang="ts">
// A song's sheet music (PDF), in the browser's own PDF viewer. Phones and browsers that can't show a
// PDF inside the page get a button that opens it in their own viewer instead.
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

const nav = navigator as Navigator & { pdfViewerEnabled?: boolean }
const inline = nav.pdfViewerEnabled !== false && !window.matchMedia('(pointer: coarse)').matches
</script>

<template>
  <div v-if="current" class="sheet-music">
    <div v-if="files.length > 1" class="sheet-music-pick">
      <select v-model="chosen" class="text-input" aria-label="Sheet music">
        <option v-for="f in files" :key="f.id" :value="f.id">{{ name(f) }}</option>
      </select>
    </div>
    <iframe v-if="inline" :key="current.id" class="sheet-music-frame" :src="urlFor(current)" :title="name(current)"></iframe>
    <div v-else class="sheet-music-open">
      <a class="btn" :href="urlFor(current)" target="_blank" rel="noopener">
        <Icon name="bookOpen" /> Open {{ name(current) }}
      </a>
    </div>
  </div>
</template>

<style>
.sheet-music {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.sheet-music-pick {
  padding: 8px 12px;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
}

.sheet-music-frame {
  flex: 1;
  width: 100%;
  border: none;
  background: white;
}

.sheet-music-open {
  margin: auto;
  padding: 20px;
}
</style>
