<script setup lang="ts">
// Control bar above a song, on one row: view, key, capo, time, tempo, the song actions, Fit and full screen.
// Keeps colour fallbacks for pages without main.css.
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { CAPO_POSITIONS, capoChord, capoChords } from '../lib/capo'
import { keyOptions } from '../lib/chords'
import type { ExportFormat, ViewMode } from '../lib/types'
import { webLink } from '../lib/webLink'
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
    /** Song details shown in the bar (the live preview's song sheet leaves them out). */
    tempo?: string
    timeSig?: string
    /** Capo fret in use (0 for none); tapping it picks another. */
    capo?: number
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
    capo: 0,
  },
)

// The song's YouTube link only when it's an ordinary web address (lib/webLink.ts).
const safeYoutubeUrl = computed(() => webLink(props.youtubeUrl))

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
  'update:capo': [capo: number]
}>()

const options = computed(() => keyOptions(props.originalKey || props.songKey))
const showKey = computed(() => props.mode === 'chords' && !!props.songKey)
const exportOpen = ref(false)
const moreOpen = ref(false)
const moreEl = ref<HTMLElement | null>(null)
const capoOpen = ref(false)

// Capo, time and tempo, for playing: in the Chords view and with the sheet music, like the old sheet header.
// Icons instead of words to save room: a capo, the time signature stacked as on a staff, a metronome.
// The capo shows even at 0, as the place to put one on.
const showDetails = computed(() => props.mode === 'chords' || props.sheetMusic)
const details = computed(() => {
  if (!showDetails.value) return []
  const items: { label: string; value: string; icon?: IconName; stack?: [string, string] }[] = []
  if (props.timeSig) {
    const [top, bottom] = props.timeSig.split('/').map((p) => p.trim())
    items.push({ label: 'Time', value: props.timeSig, stack: top && bottom ? [top, bottom] : undefined })
  }
  if (props.tempo) items.push({ label: 'Tempo', value: props.tempo, icon: 'metronome' })
  return items
})
// Full screen keeps only what's needed to play the song: no action buttons and no "Last set".
const infoText = computed(() => (props.fullscreen ? '' : props.info))

// Chords or Lyrics also leaves the sheet music (PDF) view.
function showText(m: ViewMode) {
  if (props.sheetMusic) emit('update:sheetMusic', false)
  emit('update:mode', m)
}

function closeMenus() {
  exportOpen.value = false
  moreOpen.value = false
  capoOpen.value = false
}

function choose(format: ExportFormat) {
  closeMenus()
  emit('export', format)
}

// The capo menu: the fret, and how chords show with a capo. It opens under the capo, moved left
// if it would run off the right of the screen.
const chordsWithCapo = computed({ get: () => capoChords.value, set: (v) => (capoChords.value = v) })
const capoEl = ref<HTMLElement | null>(null)
const capoMenu = ref<HTMLElement | null>(null)
const capoShift = ref(0)
// The key the capo shapes are in (song in G, capo 5: D), shown after the fret.
const capoKey = computed(() => (props.capo && props.songKey ? capoChord(props.songKey, props.capo) : ''))
const capoLabel = computed(() => {
  if (!props.capo) return 'No capo'
  return capoKey.value ? `Capo ${props.capo}, playing in ${capoKey.value}` : `Capo ${props.capo}`
})
async function toggleCapo() {
  moreOpen.value = false
  capoOpen.value = !capoOpen.value
  capoShift.value = 0
  if (!capoOpen.value) return
  await nextTick()
  const r = capoMenu.value?.getBoundingClientRect()
  if (r) capoShift.value = Math.min(0, window.innerWidth - 8 - r.right)
}
function pickCapo(n: number) {
  capoOpen.value = false
  emit('update:capo', n)
}

// Open menus close on a tap or click outside them, and on Esc.
function onPointerDown(e: PointerEvent) {
  const t = e.target as Node
  if (moreEl.value && !moreEl.value.contains(t)) moreOpen.value = false
  if (capoEl.value && !capoEl.value.contains(t)) capoOpen.value = false
}
function onKey(e: KeyboardEvent) {
  if (e.key === 'Escape') closeMenus()
}
function listen(on: boolean) {
  if (on) {
    document.addEventListener('pointerdown', onPointerDown, true)
    document.addEventListener('keydown', onKey)
  } else {
    document.removeEventListener('pointerdown', onPointerDown, true)
    document.removeEventListener('keydown', onKey)
  }
}
watch([moreOpen, capoOpen], ([more, capo]) => listen(more || capo))
watch(
  () => props.fullscreen,
  () => closeMenus(),
)
onBeforeUnmount(() => listen(false))
</script>

<template>
  <!-- One row: view, key, capo (tap to change), time, tempo; then the song actions, Fit and full screen at the right.
       A wide toolbar shows the actions as buttons; a narrower one (the side panel, a phone) keeps them
       in a More menu. -->
  <div class="song-toolbar">
    <div class="toolbar-row">
      <div class="tb-seg" role="group" aria-label="View">
        <button
          type="button"
          title="Chords"
          aria-label="Chords"
          :aria-pressed="!sheetMusic && mode === 'chords'"
          @click="showText('chords')"
        >
          <Icon name="music" />
        </button>
        <button
          type="button"
          title="Lyrics"
          aria-label="Lyrics"
          :aria-pressed="!sheetMusic && mode === 'lyrics'"
          @click="showText('lyrics')"
        >
          <Icon name="alignLeft" />
        </button>
        <button
          v-if="hasSheetMusic"
          type="button"
          title="Sheet music (PDF)"
          aria-label="Sheet music"
          :aria-pressed="sheetMusic"
          @click="emit('update:sheetMusic', true)"
        >
          <Icon name="filePdf" />
        </button>
      </div>
      <label v-if="showKey && !sheetMusic" class="key-control" for="key-select">
        <span class="key-word">Key</span>
        <select
          id="key-select"
          :value="songKey"
          @change="emit('update:songKey', ($event.target as HTMLSelectElement).value)"
        >
          <option v-for="k in options" :key="k" :value="k">{{ k }}</option>
        </select>
      </label>
      <div v-if="showDetails" ref="capoEl" class="capo-control">
        <button
          type="button"
          class="capo-btn"
          :class="{ on: capo > 0 }"
          :title="capoLabel"
          :aria-label="capo ? capoLabel : 'Capo: none'"
          aria-haspopup="dialog"
          :aria-expanded="capoOpen"
          @click="toggleCapo"
        >
          <Icon name="capo" class="song-meta-icon" />
          <span v-if="capo" aria-hidden="true">{{ capo }}</span>
          <span v-if="capoKey" class="capo-key" aria-hidden="true">({{ capoKey }})</span>
        </button>
        <div
          v-if="capoOpen"
          ref="capoMenu"
          class="menu-popover capo-menu"
          role="dialog"
          aria-label="Capo"
          :style="{ transform: capoShift ? `translateX(${capoShift}px)` : undefined }"
        >
          <span class="capo-menu-label" id="capo-fret-label">Capo</span>
          <div class="capo-frets" role="group" aria-labelledby="capo-fret-label">
            <button
              v-for="n in CAPO_POSITIONS"
              :key="n"
              type="button"
              :aria-pressed="capo === n"
              :aria-label="n ? `Capo ${n}` : 'No capo'"
              :title="songKey ? `Playing in ${capoChord(songKey, n)}` : undefined"
              @click="pickCapo(n)"
            >
              <span>{{ n || '–' }}</span>
              <span v-if="songKey" class="fret-key" aria-hidden="true">({{ capoChord(songKey, n) }})</span>
            </button>
          </div>
          <span class="capo-menu-label" id="capo-chords-label">Chords with a capo</span>
          <div class="tb-seg capo-chords" role="group" aria-labelledby="capo-chords-label">
            <button type="button" :aria-pressed="chordsWithCapo === 'capo'" @click="chordsWithCapo = 'capo'">Capo chords</button>
            <button type="button" :aria-pressed="chordsWithCapo === 'both'" @click="chordsWithCapo = 'both'">
              Capo + actual
            </button>
          </div>
        </div>
      </div>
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
      <div v-if="infoText" class="info-text" :title="infoText">{{ infoText }}</div>
      <div class="toolbar-end">
        <template v-if="!fullscreen">
          <div class="actions-inline">
            <a v-if="safeYoutubeUrl" class="control-btn" :href="safeYoutubeUrl" target="_blank" rel="noopener" title="YouTube" aria-label="YouTube">
              <Icon name="youtube" />
            </a>
            <button class="control-btn" title="Print" aria-label="Print" @click="emit('print')"><Icon name="print" /></button>
            <template v-if="canExport">
              <button class="control-btn" title="Save PDF" aria-label="Save PDF" @click="choose('pdf')"><Icon name="filePdf" /></button>
              <span class="export-menu">
                <button class="control-btn" title="Export…" aria-label="Export" :aria-expanded="exportOpen" @click="exportOpen = !exportOpen">
                  <Icon name="fileExport" />
                </button>
                <div v-if="exportOpen" class="menu-popover" @mouseleave="exportOpen = false">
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
          </div>
          <div ref="moreEl" class="export-menu actions-more">
            <button
              class="control-btn"
              title="More"
              aria-label="More"
              aria-haspopup="menu"
              :aria-expanded="moreOpen"
              @click="moreOpen = !moreOpen"
            >
              <Icon name="ellipsis" />
            </button>
            <div v-if="moreOpen" class="menu-popover more-menu" role="menu">
              <div v-if="infoText" class="more-info">{{ infoText }}</div>
              <a v-if="safeYoutubeUrl" role="menuitem" :href="safeYoutubeUrl" target="_blank" rel="noopener" @click="closeMenus">
                <Icon name="youtube" /> YouTube
              </a>
              <button role="menuitem" @click="closeMenus(), emit('print')"><Icon name="print" /> Print</button>
              <template v-if="canExport">
                <button role="menuitem" @click="choose('pdf')"><Icon name="filePdf" /> Save PDF ({{ mode }})</button>
                <button role="menuitem" @click="choose('html')"><Icon name="fileCode" /> Web page (HTML)</button>
                <button role="menuitem" @click="choose('text')"><Icon name="fileLines" /> Lyrics text file</button>
                <button role="menuitem" @click="choose('chordpro')"><Icon name="download" /> ChordPro</button>
                <button role="menuitem" @click="choose('opensong')"><Icon name="download" /> OpenSong</button>
              </template>
              <button v-if="canEdit" role="menuitem" @click="closeMenus(), emit('edit')"><Icon name="pen" /> Edit song</button>
              <button role="menuitem" @click="closeMenus(), emit('update:dark', !dark)">
                <Icon :name="dark ? 'moonSolid' : 'moonRegular'" /> {{ dark ? 'Light mode' : 'Dark mode' }}
              </button>
            </div>
          </div>
        </template>
        <button
          v-if="canFit && !sheetMusic"
          type="button"
          class="control-btn fit-toggle"
          aria-label="Fit"
          :title="fit ? 'Fit is on: back to the standard text size' : 'Fit: shrink the text to show the whole song'"
          :aria-pressed="fit"
          @click="emit('update:fit', !fit)"
        >
          <Icon name="fit" />
        </button>
        <button
          class="control-btn"
          :title="fullscreen ? 'Exit full screen (Esc or Ctrl+F)' : 'Full screen (Ctrl+F)'"
          :aria-label="fullscreen ? 'Exit full screen' : 'Full screen'"
          @click="emit('fullscreen')"
        >
          <Icon :name="fullscreen ? 'compress' : 'expand'" />
        </button>
      </div>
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

  /* The row lays itself out by the toolbar's own width (a side panel on a computer, the screen on a phone). */
  container-type: inline-size;
  color: var(--tb-text);
  background-color: var(--tb-surface);
  border-bottom: 1px solid var(--tb-border);
  padding: 6px 8px 6px 10px;
  font-family: var(--font, 'Inter Variable', Inter, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif);
  font-size: 14px;
}

.toolbar-row {
  display: flex;
  align-items: center;
  flex-wrap: nowrap;
  gap: 8px;
  min-width: 0;
}

.tb-seg {
  display: inline-flex;
  flex: none;
  padding: 3px;
  gap: 2px;
  border-radius: 9px;
  background: var(--tb-bg);
}

.tb-seg button {
  min-height: 30px;
  width: 36px;
  padding: 0;
  border: 0;
  border-radius: 7px;
  background: transparent;
  color: var(--tb-text-2);
  font: inherit;
  font-size: 15px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.tb-seg button:hover {
  color: var(--tb-text);
}

.tb-seg button[aria-pressed='true'] {
  background: var(--tb-surface);
  color: var(--tb-accent-text);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.14);
}

.key-control {
  display: inline-flex;
  flex: none;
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

/* Capo, time and tempo: clipped rather than wrapped if a long value doesn't fit. */
.song-meta {
  display: flex;
  flex: 0 1 auto;
  flex-wrap: nowrap;
  align-items: center;
  column-gap: 12px;
  min-width: 0;
  overflow: hidden;
  margin: 0;
  padding: 0 2px;
  list-style: none;
  white-space: nowrap;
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

/* "Last set": in the row when there's room for it and the actions, otherwise at the top of the More menu. */
.info-text {
  display: none;
  flex: 1 1 0;
  min-width: 0;
  font-size: 12px;
  color: var(--tb-text-2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.toolbar-end {
  display: flex;
  flex: none;
  align-items: center;
  gap: 2px;
  margin-left: auto;
}

.actions-inline {
  display: none;
  align-items: center;
  gap: 2px;
}

.actions-more {
  display: inline-flex;
}

.menu-popover.more-menu {
  z-index: 30;
}

.more-menu a {
  color: var(--tb-text);
  text-decoration: none;
  min-height: 36px;
  padding: 0 10px;
  border-radius: 6px;
  font-size: 14px;
  font-weight: 500;
  display: flex;
  gap: 10px;
  align-items: center;
}

.more-menu a:hover {
  background-color: var(--tb-hover);
}

.more-menu a .icon {
  color: var(--tb-text-2);
}

.more-info {
  padding: 4px 10px 8px;
  margin-bottom: 4px;
  border-bottom: 1px solid var(--tb-border);
  font-size: 12px;
  color: var(--tb-text-2);
  white-space: normal;
}

@container (min-width: 860px) {
  .info-text {
    display: block;
  }
  .actions-inline {
    display: flex;
  }
  .actions-more {
    display: none;
  }
}

/* Capo: a button that opens the capo menu. With a capo on, it takes the capo chord color. */
.capo-control {
  position: relative;
  flex: none;
}

.capo-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  height: 32px;
  padding: 0 6px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  color: var(--tb-text);
  font: inherit;
  font-size: 15px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  cursor: pointer;
}

.capo-key {
  font-size: 13px;
  font-weight: 600;
}

.capo-btn:hover {
  background: var(--tb-hover);
}

.capo-btn.on,
.capo-btn.on .song-meta-icon {
  color: var(--capo-chord, #b35a00);
}

.menu-popover.capo-menu {
  left: 0;
  right: auto;
  z-index: 30;
  min-width: 0;
  width: 272px;
  padding: 10px;
  gap: 6px;
}

.capo-menu-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--tb-text-2);
}

.capo-frets {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 4px;
  margin-bottom: 4px;
}

.capo-menu .capo-frets button {
  flex-direction: column;
  justify-content: center;
  gap: 0;
  min-height: 44px;
  padding: 2px 0;
  line-height: 1.15;
  border: 1px solid var(--tb-border);
  font-variant-numeric: tabular-nums;
}

/* Under each fret, the key its chord shapes are in. */
.capo-menu .fret-key {
  font-size: 11px;
  font-weight: 500;
  color: var(--tb-text-2);
}

.capo-menu .capo-frets button[aria-pressed='true'] .fret-key {
  color: inherit;
}

.capo-menu .capo-frets button[aria-pressed='true'] {
  border-color: transparent;
  background: var(--tb-accent-soft);
  color: var(--tb-accent-text);
  font-weight: 700;
}

.capo-menu .capo-chords {
  display: flex;
}

.capo-menu .capo-chords button {
  flex: 1;
  width: auto;
  justify-content: center;
  padding: 0 6px;
  font-size: 13px;
  color: var(--tb-text-2);
}

.capo-menu .capo-chords button[aria-pressed='true'] {
  color: var(--tb-text);
  font-weight: 600;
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

.fit-toggle[aria-pressed='true'] {
  background: var(--tb-accent-soft);
  color: var(--tb-accent-text);
}

@media (max-width: 600px) {
  .song-toolbar {
    padding: 6px 4px 6px 8px;
  }
  .control-btn {
    width: 36px;
    height: 40px;
    font-size: 19px;
  }
  .tb-seg button {
    min-height: 34px;
    width: 32px;
    font-size: 16px;
  }
  .key-control {
    height: 40px;
  }
}

/* A narrow toolbar keeps the key's label for screen readers only, so the row stays one line. */
@container (max-width: 440px) {
  .toolbar-row {
    gap: 4px;
  }
  .tb-seg button {
    width: 30px;
  }
  .actions-more .control-btn {
    width: 30px;
  }
  .capo-btn {
    padding: 0 3px;
    gap: 3px;
  }
  .key-control {
    padding: 0 2px 0 6px;
    gap: 0;
  }
  #key-select {
    padding: 2px 0;
  }
  .key-word {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip: rect(0 0 0 0);
    white-space: nowrap;
  }
  .song-meta {
    column-gap: 7px;
  }
}

@media print {
  .song-toolbar {
    display: none !important;
  }
}
</style>
