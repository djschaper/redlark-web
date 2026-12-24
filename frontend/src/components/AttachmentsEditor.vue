<script setup lang="ts">
// Edit page: add, label, reorder and remove a song's audio recordings and sheet music (PDF).
import { onMounted, ref } from 'vue'
import { api } from '../lib/api'
import type { Attachment } from '../lib/types'
import { useAppStore } from '../stores/app'
import { usePreviewStore } from '../stores/preview'
import Icon from './Icon.vue'

const props = defineProps<{ songId: string }>()
const app = useAppStore()
const preview = usePreviewStore()
const files = ref<Attachment[]>([])
const busy = ref(false)
const ACCEPT = 'audio/mpeg,audio/mp4,audio/x-m4a,audio/wav,audio/x-wav,audio/ogg,application/pdf,.mp3,.m4a,.wav,.ogg,.pdf'

async function load() {
  try {
    files.value = await api.attachments(app.libraryId, props.songId)
  } catch (e) {
    app.fail(e)
  }
}

onMounted(load)

function changed() {
  // Refresh the song the preview shows (and caches), so it picks up the new files.
  preview
    .fetchSong(props.songId, true)
    .then((song) => preview.song?.id === props.songId && preview.replace(song))
    .catch(() => preview.forget(props.songId))
}

async function add(e: Event) {
  const input = e.target as HTMLInputElement
  const chosen = [...(input.files ?? [])]
  input.value = ''
  if (!chosen.length) return
  busy.value = true
  try {
    for (const f of chosen) {
      files.value.push(await api.uploadAttachment(app.libraryId, props.songId, f))
    }
    app.notify(chosen.length === 1 ? `Added ${chosen[0].name}` : `Added ${chosen.length} files`)
  } catch (err) {
    app.fail(err)
  } finally {
    busy.value = false
    changed()
  }
}

async function relabel(a: Attachment, label: string) {
  if (label.trim() === a.label) return
  try {
    Object.assign(a, await api.updateAttachment(app.libraryId, a.id, { label }))
    changed()
  } catch (e) {
    app.fail(e)
  }
}

async function move(index: number, delta: number) {
  const ids = files.value.map((f) => f.id)
  const [id] = ids.splice(index, 1)
  ids.splice(index + delta, 0, id)
  try {
    files.value = await api.reorderAttachments(app.libraryId, props.songId, ids)
    changed()
  } catch (e) {
    app.fail(e)
  }
}

async function remove(a: Attachment) {
  if (!confirm(`Remove "${a.label || a.filename}" from this song?`)) return
  try {
    await api.deleteAttachment(app.libraryId, a.id)
    files.value = files.value.filter((f) => f.id !== a.id)
    changed()
  } catch (e) {
    app.fail(e)
  }
}

function size(bytes: number): string {
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`
}
</script>

<template>
  <div class="attachments-editor">
    <ul v-if="files.length" class="attachment-list">
      <li v-for="(a, i) in files" :key="a.id" class="attachment-row">
        <Icon :name="a.kind === 'pdf' ? 'filePdf' : 'fileAudio'" />
        <a class="attachment-name" :href="api.attachmentUrl(app.libraryId, a.id)" target="_blank" rel="noopener">
          {{ a.filename }}
        </a>
        <small class="muted">{{ size(a.size_bytes) }}</small>
        <input
          class="text-input attachment-label"
          :value="a.label"
          placeholder="Label, e.g. Rehearsal Dec 14"
          maxlength="255"
          @change="relabel(a, ($event.target as HTMLInputElement).value)"
        />
        <button class="icon-btn" title="Move up" :disabled="i === 0" @click="move(i, -1)"><Icon name="arrowUp" /></button>
        <button class="icon-btn" title="Move down" :disabled="i === files.length - 1" @click="move(i, 1)">
          <Icon name="arrowDown" />
        </button>
        <button class="icon-btn" title="Remove" @click="remove(a)"><Icon name="trash" /></button>
      </li>
    </ul>
    <div class="row">
      <label class="btn secondary">
        <Icon name="paperclip" /> Add audio or PDF
        <input type="file" hidden multiple :accept="ACCEPT" @change="add" />
      </label>
      <span v-if="busy" class="mini-loader"></span>
      <small class="muted">MP3, M4A, WAV or OGG recordings, and PDF sheet music</small>
    </div>
  </div>
</template>

<style>
.attachment-list {
  list-style: none;
  margin: 0 0 8px;
  padding: 0;
}

.attachment-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 0;
  border-bottom: 1px solid var(--border);
}

.attachment-row > .icon {
  color: var(--text-2);
}

.attachment-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: inherit;
}

.attachment-label {
  flex: 1;
  min-width: 0;
}

.icon-btn {
  background: none;
  border: none;
  border-radius: var(--radius);
  color: var(--text-2);
  cursor: pointer;
  width: 32px;
  height: 32px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.icon-btn:hover:not(:disabled) {
  background: var(--hover-bg);
  color: var(--text);
}

.icon-btn:disabled {
  opacity: 0.3;
  cursor: default;
}

@media (max-width: 600px) {
  .attachment-row {
    flex-wrap: wrap;
  }
  .attachment-label {
    flex-basis: 100%;
    order: 5;
  }
}
</style>
