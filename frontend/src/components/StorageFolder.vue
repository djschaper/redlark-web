<script setup lang="ts">
// Where this device keeps Redlark's songs, sets and files: the browser's own storage, or a folder the
// user picks (where the browser allows it), as ordinary files they can open. On the Libraries page,
// under This device, next to Import / Export.
import { computed, onMounted } from 'vue'
import { folderSupported } from '../lib/folder'
import { useOfflineStore, type FolderChoice, type FolderQuestion } from '../stores/offline'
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

const QUESTION_TEXT: Record<FolderQuestion['why'], string> = {
  removed: 'was deleted from the folder.',
  both: 'was changed in the folder and in Redlark since the last save.',
  readonly: "was changed in the folder, but you can't change this library.",
  unreadable: "was changed in the folder, but Redlark can't read it as a song or set.",
}
const kindText = (q: FolderQuestion) => (q.kind === 'set' ? 'set' : 'song')
const answer = (q: FolderQuestion, choice: FolderChoice) => run(() => offline.answerFolder(q, choice))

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
        <button class="btn secondary small" @click="run(offline.chooseFolder)">
          <Icon name="folderOpen" /> Choose a folder
        </button>
      </div>
    </template>

    <template v-else>
      <p class="storage-folder-name"><Icon name="folderOpen" /> <b>{{ name }}</b></p>
      <template v-if="offline.folderState === 'ready'">
        <p class="muted">
          Each library has its own folder here, with <b>Songs</b> and <b>Sets</b> as OpenSong files and sheet music and
          recordings in <b>Attachments</b>. Whenever Redlark opens with signal, it saves what changed on both sides:
          edits to these files, and new song files put in <b>Songs</b>, go into Redlark as if made in the app.
        </p>
        <p v-if="offline.saving" class="muted folder-progress">
          {{ offline.progress || 'Saving into the folder' }}. The first save of a big library can take a few minutes.
          If Redlark is closed before it's done, it carries on from there next time.
        </p>
      </template>
      <p v-else-if="offline.folderState === 'missing'" class="error-text">
        Redlark can't find this folder. It may have been moved, renamed or deleted. Choose it again, or another one.
      </p>
      <p v-else class="warning-text">
        Redlark needs your OK to open this folder again. Until then, songs and sets aren't saved on this device.
      </p>
      <ul v-if="offline.folderQuestions.length" class="folder-questions">
        <li v-for="q in offline.folderQuestions" :key="q.path">
          <p>
            The {{ kindText(q) }} <b>{{ q.file.replace(/^(Songs|Sets)\//, '') }}</b> in {{ q.library }}
            {{ QUESTION_TEXT[q.why] }}
            <small v-if="q.error" class="muted">({{ q.error }})</small>
          </p>
          <div class="row">
            <template v-if="q.why === 'removed'">
              <button class="btn danger small" :disabled="offline.saving" @click="answer(q, 'delete')">
                Delete from Redlark
              </button>
              <button class="btn secondary small" :disabled="offline.saving" @click="answer(q, 'restore')">
                Put it back
              </button>
            </template>
            <template v-else-if="q.why === 'both'">
              <button class="btn secondary small" :disabled="offline.saving" @click="answer(q, 'folder')">
                Keep the folder's
              </button>
              <button class="btn secondary small" :disabled="offline.saving" @click="answer(q, 'redlark')">
                Keep Redlark's
              </button>
            </template>
            <button v-else class="btn secondary small" :disabled="offline.saving" @click="answer(q, 'redlark')">
              Use Redlark's version
            </button>
          </div>
        </li>
      </ul>
      <div class="row">
        <button
          v-if="offline.folderState === 'prompt' || offline.folderState === 'denied'"
          class="btn small"
          @click="run(offline.allowFolder)"
        >
          Allow
        </button>
        <button class="btn secondary small" @click="run(offline.chooseFolder)">
          {{ offline.folderState === 'missing' ? 'Choose a folder' : 'Change folder' }}
        </button>
        <button class="btn secondary small" @click="stopUsing">Use browser storage</button>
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

.folder-questions {
  list-style: none;
  margin: 0 0 10px;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.folder-questions li {
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--warn-soft);
  padding: 10px 12px;
}

.storage-folder .warning-text {
  color: var(--warn-text);
}
</style>
