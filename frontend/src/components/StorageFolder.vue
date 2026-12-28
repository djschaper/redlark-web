<script setup lang="ts">
// Where this device keeps Redlark's songs, sets and files: the browser's own storage, or a folder the
// user picks (where the browser allows it), as ordinary files they can open. On the Libraries page,
// under This device, next to Import / Export.
import { computed, onMounted } from 'vue'
import { folderSupported } from '../lib/folder'
import { useOfflineStore } from '../stores/offline'
import Icon from './Icon.vue'

const offline = useOfflineStore()
const name = computed(() => offline.folderName)
const using = computed(() => offline.folderState !== 'none')

async function run(action: () => Promise<void>) {
  try {
    await action()
  } catch (e) {
    offline.lastError = e instanceof Error ? e.message : String(e)
  }
}

function stopUsing() {
  if (
    !confirm(
      `Keep songs, sets and files in this browser's own storage again? The files in ${name.value} stay where they are, and Redlark stops changing them.`,
    )
  )
    return
  run(offline.useBrowserStorage)
}

onMounted(() => offline.checkFolder())
</script>

<template>
  <div class="storage-folder field">
    <span class="label">Where files are kept</span>

    <template v-if="!folderSupported">
      <p class="muted">
        In this browser's own storage, which can't be opened as a folder. Chrome or Edge on a computer, or Chrome on
        Android, can keep them in a folder you choose. You can still copy songs in and out with Import / Export below.
      </p>
    </template>

    <template v-else-if="!using">
      <p class="muted">
        In this browser's own storage, which can't be opened as a folder. Choose a folder to keep your songs, sets,
        sheet music and recordings there as ordinary files you can open.
      </p>
      <div class="row">
        <button class="btn secondary small" :disabled="offline.saving" @click="run(offline.chooseFolder)">
          <Icon name="folderOpen" /> Choose a folder
        </button>
      </div>
    </template>

    <template v-else>
      <p class="storage-folder-name"><Icon name="folderOpen" /> <b>{{ name }}</b></p>
      <p v-if="offline.folderState === 'ready'" class="muted">
        Each library has its own folder here, with <b>Songs</b> and <b>Sets</b> as OpenSong files and sheet music and
        recordings in <b>Attachments</b>. Redlark updates them whenever it has signal. Changes made to these files
        outside Redlark aren't read back in, so use Import below to bring them in.
      </p>
      <p v-else-if="offline.folderState === 'missing'" class="error-text">
        Redlark can't find this folder. It may have been moved, renamed or deleted. Choose it again, or another one.
      </p>
      <p v-else class="warning-text">
        Redlark needs your OK to open this folder again. Until then, songs and sets aren't saved on this device.
      </p>
      <div class="row">
        <button
          v-if="offline.folderState === 'prompt' || offline.folderState === 'denied'"
          class="btn small"
          @click="run(offline.allowFolder)"
        >
          Allow
        </button>
        <button class="btn secondary small" :disabled="offline.saving" @click="run(offline.chooseFolder)">
          {{ offline.folderState === 'missing' ? 'Choose a folder' : 'Change folder' }}
        </button>
        <button class="btn secondary small" :disabled="offline.saving" @click="stopUsing">Use browser storage</button>
      </div>
    </template>
  </div>
</template>

<style>
.storage-folder p {
  margin: 0 0 8px;
  line-height: 1.45;
}

.storage-folder-name {
  display: flex;
  align-items: center;
  gap: 6px;
}

.storage-folder .warning-text {
  color: var(--warn-text);
}
</style>
