<script setup lang="ts">
// Control bar above a song: view, key, and action buttons. Also used in exported HTML (no main.css there).
import { computed, ref } from 'vue'
import { keyOptions } from '../lib/chords'
import type { ExportFormat, ViewMode } from '../lib/types'
import Icon, { type IconName } from './Icon.vue'

const props = withDefaults(
  defineProps<{
    songKey: string
    originalKey: string
    info?: string
    dark: boolean
    mode: ViewMode
    youtubeUrl?: string
    canExport?: boolean
    canEdit?: boolean
    fullscreen?: boolean
    hasSheetMusic?: boolean
    sheetMusic?: boolean
    /** Show the fit-the-whole-song switch (live preview only). */
    canFit?: boolean
    fit?: boolean
    /** Song details shown under the buttons (the live preview's song sheet leaves them out). */
    tempo?: string
    timeSig?: string
    capo?: string
  }>(),
  {
    info: '',
    youtubeUrl: '',
    canExport: true,
    canEdit: false,
    fullscreen: false,
    hasSheetMusic: false,
    sheetMusic: false,
    canFit: false,
    fit: false,
    tempo: '',
    timeSig: '',
    capo: '',
  },
)

const emit = defineEmits<{
  'update:songKey': [key: string]
  'update:dark': [dark: boolean]
  'update:mode': [mode: ViewMode]
  print: []
  export: [format: ExportFormat]
  edit: []
  fullscreen: []
  'update:sheetMusic': [show: boolean]
  'update:fit': [fit: boolean]
}>()

const options = computed(() => keyOptions(props.originalKey || props.songKey))
const showKey = computed(() => props.mode === 'chords' && !!props.songKey)
const menuOpen = ref(false)

// Tempo, time and capo, for playing: in the Chords view and with the sheet music, like the old sheet header.
// Icons instead of words to save room: a metronome, the time signature stacked as on a staff, a capo.
const details = computed(() => {
  if (props.mode !== 'chords' && !props.sheetMusic) return []
  const items: { label: string; value: string; icon?: IconName; stack?: [string, string] }[] = []
  if (props.tempo) items.push({ label: 'Tempo', value: props.tempo, icon: 'metronome' })
  if (props.timeSig) {
    const [top, bottom] = props.timeSig.split('/').map((p) => p.trim())
    items.push({ label: 'Time', value: props.timeSig, stack: top && bottom ? [top, bottom] : undefined })
  }
  if (props.capo) items.push({ label: 'Capo', value: props.capo, icon: 'capo' })
  return items
})
// Full screen keeps only what's needed to play the song: no action buttons and no "Last set".
const infoText = computed(() => (props.fullscreen ? '' : props.info))

// Chords or Lyrics also leaves the sheet music (PDF) view.
function showText(m: ViewMode) {
  if (props.sheetMusic) emit('update:sheetMusic', false)
  emit('update:mode', m)
}

function choose(format: ExportFormat) {
  menuOpen.value = false
  emit('export', format)
}
</script>

<template>
  <div class="song-toolbar">
    <div class="toolbar-row">
      <div class="tb-seg" role="group" aria-label="View">
        <button type="button" :aria-pressed="!sheetMusic && mode === 'chords'" @click="showText('chords')">Chords</button>
        <button type="button" :aria-pressed="!sheetMusic && mode === 'lyrics'" @click="showText('lyrics')">Lyrics</button>
        <button
          v-if="hasSheetMusic"
          type="button"
          title="Show sheet music"
          :aria-pressed="sheetMusic"
          @click="emit('update:sheetMusic', true)"
        >
          PDF
        </button>
      </div>
      <label v-if="showKey && !sheetMusic" class="key-control" for="key-select">
        Key
        <select
          id="key-select"
          :value="songKey"
          @change="emit('update:songKey', ($event.target as HTMLSelectElement).value)"
        >
          <option v-for="k in options" :key="k" :value="k">{{ k }}</option>
        </select>
      </label>
      <button
        v-if="canFit && !sheetMusic"
        type="button"
        class="fit-toggle"
        :title="fit ? 'Back to the standard text size' : 'Shrink the text to fit the whole song on screen'"
        :aria-pressed="fit"
        @click="emit('update:fit', !fit)"
      >
        Fit
      </button>
      <span class="toolbar-spacer"></span>
      <button
        v-if="fullscreen"
        class="control-btn"
        title="Exit full screen (Esc or Ctrl+F)"
        aria-label="Exit full screen"
        @click="emit('fullscreen')"
      >
        <Icon name="compress" />
      </button>
      <div v-else class="toolbar-buttons">
        <a v-if="youtubeUrl" class="control-btn" :href="youtubeUrl" target="_blank" rel="noopener" title="YouTube" aria-label="YouTube">
          <Icon name="youtube" />
        </a>
        <button class="control-btn" title="Print" aria-label="Print" @click="emit('print')"><Icon name="print" /></button>
        <template v-if="canExport">
          <button class="control-btn" title="Save PDF" aria-label="Save PDF" @click="choose('pdf')"><Icon name="filePdf" /></button>
          <span class="export-menu">
            <button class="control-btn" title="Export…" aria-label="Export" :aria-expanded="menuOpen" @click="menuOpen = !menuOpen">
              <Icon name="fileExport" />
            </button>
            <div v-if="menuOpen" class="menu-popover" @mouseleave="menuOpen = false">
              <button @click="choose('pdf')"><Icon name="filePdf" /> PDF ({{ mode }})</button>
              <button @click="choose('html')"><Icon name="fileCode" /> Web page (HTML)</button>
              <button @click="choose('text')"><Icon name="fileLines" /> Lyrics text file</button>
              <button @click="choose('chordpro')"><Icon name="download" /> ChordPro</button>
              <button @click="choose('opensong')"><Icon name="download" /> OpenSong</button>
            </div>
          </span>
        </template>
        <button v-if="canEdit" class="control-btn" title="Edit song" aria-label="Edit song" @click="emit('edit')">
          <Icon name="pen" />
        </button>
        <button
          class="control-btn"
          :title="dark ? 'Light mode' : 'Dark mode'"
          :aria-label="dark ? 'Light mode' : 'Dark mode'"
          @click="emit('update:dark', !dark)"
        >
          <Icon :name="dark ? 'moonSolid' : 'moonRegular'" />
        </button>
        <button class="control-btn" title="Full screen (Ctrl+F)" aria-label="Full screen" @click="emit('fullscreen')">
          <Icon name="expand" />
        </button>
      </div>
    </div>
    <div v-if="details.length || infoText" class="toolbar-info">
      <ul v-if="details.length" class="song-meta">
        <li v-for="d in details" :key="d.label" class="song-meta-item" :title="`${d.label} ${d.value}`">
          <span class="visually-hidden">{{ d.label }} {{ d.value }}</span>
          <span aria-hidden="true" class="song-meta-shown">
            <Icon v-if="d.icon" :name="d.icon" class="song-meta-icon" />
            <span v-if="d.stack" class="time-sig"><span>{{ d.stack[0] }}</span><span>{{ d.stack[1] }}</span></span>
            <template v-else>{{ d.value }}</template>
          </span>
        </li>
      </ul>
      <div v-if="infoText" class="info-text">{{ infoText }}</div>
    </div>
  </div>
</template>

<style>
/* Colours fall back to the light theme where main.css isn't loaded (exported HTML). */
.song-toolbar {
  --tb-surface: var(--surface, #ffffff);
  --tb-bg: var(--bg, #f3f5f8);
  --tb-border: var(--border, #e1e6ed);
  --tb-text: var(--text, #17202b);
  --tb-text-2: var(--text-2, #5c6777);
  --tb-hover: var(--hover-bg, rgba(120, 135, 155, 0.14));
  --tb-accent-soft: var(--accent-soft, #e5f1f9);
  --tb-accent-text: var(--accent-text, #155d84);

  color: var(--tb-text);
  background-color: var(--tb-surface);
  border-bottom: 1px solid var(--tb-border);
  padding: 8px 10px 8px 12px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-family: var(--font, 'Inter Variable', Inter, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif);
  font-size: 14px;
}

.toolbar-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.toolbar-spacer {
  flex: 1;
}

.tb-seg {
  display: inline-flex;
  padding: 3px;
  gap: 2px;
  border-radius: 9px;
  background: var(--tb-bg);
}

.tb-seg button {
  min-height: 30px;
  padding: 0 12px;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--tb-text-2);
  font: inherit;
  font-weight: 500;
  cursor: pointer;
}

.tb-seg button:hover {
  color: var(--tb-text);
}

.tb-seg button[aria-pressed='true'] {
  background: var(--tb-surface);
  color: var(--tb-text);
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.14);
}

.key-control {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 36px;
  padding: 0 4px 0 12px;
  border-radius: 8px;
  background: var(--tb-accent-soft);
  color: var(--tb-accent-text);
  font-weight: 600;
  cursor: pointer;
}

#key-select {
  border: none;
  color: inherit;
  font: inherit;
  font-weight: 700;
  background-color: transparent;
  outline: none;
  cursor: pointer;
  padding: 2px 4px;
  border-radius: 4px;
}

#key-select:focus-visible {
  outline: 2px solid currentColor;
}

#key-select option {
  color: #17202b;
  background: #ffffff;
}

.fit-toggle {
  height: 36px;
  padding: 0 12px;
  border: 1px solid var(--tb-border);
  border-radius: 8px;
  background: transparent;
  color: var(--tb-text-2);
  font: inherit;
  font-weight: 600;
  cursor: pointer;
}

.fit-toggle:hover {
  background: var(--tb-hover);
  color: var(--tb-text);
}

.fit-toggle[aria-pressed='true'] {
  border-color: transparent;
  background: var(--tb-accent-soft);
  color: var(--tb-accent-text);
}

.toolbar-info {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  column-gap: 16px;
  row-gap: 2px;
}

.song-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  column-gap: 14px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.song-meta-item {
  display: flex;
  align-items: center;
}

.song-meta-shown {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 15px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}

.song-meta-icon {
  color: var(--tb-text-2);
  font-size: 15px;
}

/* The time signature as written on a staff: one number over the other. */
.time-sig {
  display: inline-flex;
  flex-direction: column;
  align-items: center;
  font-size: 11px;
  line-height: 1;
  font-weight: 700;
}

.visually-hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
}

.info-text {
  font-size: 12px;
  color: var(--tb-text-2);
  min-width: 0;
}

.song-meta + .info-text {
  margin-left: auto;
}

.toolbar-buttons {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 2px;
}

.control-btn {
  background: none;
  border: none;
  border-radius: 8px;
  color: var(--tb-text-2);
  font-size: 17px;
  width: 36px;
  height: 36px;
  padding: 0;
  cursor: pointer;
  transition: background-color 0.12s, color 0.12s;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  text-decoration: none;
}

.control-btn:hover {
  background: var(--tb-hover);
  color: var(--tb-text);
}

@media (max-width: 600px) {
  .control-btn {
    width: 42px;
    height: 42px;
    font-size: 19px;
  }
  .tb-seg button {
    min-height: 36px;
  }
  .key-control,
  .fit-toggle {
    height: 42px;
  }
}

@media print {
  .song-toolbar {
    display: none !important;
  }
}
</style>
