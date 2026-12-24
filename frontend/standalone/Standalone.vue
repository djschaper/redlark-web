<script setup lang="ts">
// Self-contained viewer for exported HTML files and PDF rendering.
import { nextTick, onMounted, reactive, ref } from 'vue'
import { useFullscreen } from '../src/lib/fullscreen'
import SongSheet from '../src/components/SongSheet.vue'
import SongToolbar from '../src/components/SongToolbar.vue'
import type { StandaloneData, ViewMode } from '../src/lib/types'

const props = defineProps<{ data: StandaloneData }>()

const dark = ref(props.data.dark && !props.data.print)
const mode = ref<ViewMode>(props.data.mode)
const keys = reactive<Record<number, string>>({})
const wrappers = ref<HTMLElement[]>([])
const fsTarget = ref<HTMLElement | null>(null)
// Ctrl+F shows the song at the top of the view full screen.
const fs = useFullscreen(fsTarget, {
  shortcutTarget: () =>
    props.data.print ? null : (wrappers.value.find((w) => w.getBoundingClientRect().bottom > 80) ?? null),
})
function toggleFullscreen(i: number) {
  fsTarget.value = wrappers.value[i] ?? null
  fs.toggle()
}
// Letter (8.5in) minus 0.5in side margins, at 96 CSS px per inch (see backend render/pdf.py).
const PRINT_WIDTH = 7.5 * 96

props.data.songs.forEach((s, i) => (keys[i] = s.key))

// Chords in the color chosen in Settings (theme or custom), when it isn't Redlark blue.
const HEX = /^#[0-9a-f]{6}$/i
const chordStyle: Record<string, string> = {}
if (props.data.chord_color && HEX.test(props.data.chord_color)) chordStyle['--chord-light'] = props.data.chord_color
if (props.data.chord_color_dark && HEX.test(props.data.chord_color_dark)) chordStyle['--chord-dark'] = props.data.chord_color_dark

function printPage() {
  window.print()
}

onMounted(async () => {
  await nextTick()
  if (document.fonts) await document.fonts.ready
  ;(window as unknown as { __REDLARK_READY__: boolean }).__REDLARK_READY__ = true
})
</script>

<template>
  <div class="standalone" :class="{ dark, print: data.print }" :style="chordStyle">
    <div
      v-for="(song, i) in data.songs"
      :key="i"
      ref="wrappers"
      class="song-wrapper"
      :class="{ 'is-fullscreen': fs.active.value && fsTarget === wrappers[i] }"
    >
      <SongToolbar
        v-if="!data.print"
        :song-key="keys[i]"
        :original-key="song.original_key || song.key"
        :dark="dark"
        :mode="mode"
        :youtube-url="song.youtube_url"
        :can-export="false"
        :fullscreen="fs.active.value && fsTarget === wrappers[i]"
        @update:song-key="(k) => (keys[i] = k)"
        @update:dark="(d) => (dark = d)"
        @update:mode="(m) => (mode = m)"
        @print="printPage"
        @fullscreen="toggleFullscreen(i)"
      />
      <SongSheet :song="song" :target-key="keys[i]" :mode="mode"
        :max-columns="data.print ? 2 : 4"
        :fit-width="data.print ? PRINT_WIDTH : 0"
        :highlight-chords="!!data.highlight_chords"
      />
    </div>
  </div>
</template>

<style>
html,
body {
  margin: 0;
  background: white;
}
.standalone {
  --sheet-bg: white;
  --sheet-fg: black;
  --sheet-chord: var(--chord-light, #1f78a8); /* Redlark blue, when chords are highlighted */
  min-height: 100vh;
  background: var(--sheet-bg);
}
.standalone.dark {
  --sheet-bg: #1f1f1f;
  --sheet-fg: #efefef;
  --sheet-chord: var(--chord-dark, #4aaee6);
  /* Song toolbar colours (see SongToolbar.vue) */
  --surface: #161d26;
  --bg: #0e131a;
  --border: #29323f;
  --text: #e7ecf3;
  --text-2: #a3aebc;
  --hover-bg: rgba(160, 175, 195, 0.14);
  --accent-soft: #16354d;
  --accent-text: #8fd0f5;
}
.standalone:not(.print) .song-wrapper {
  margin-bottom: 24px;
}
.song-wrapper.is-fullscreen {
  position: fixed;
  inset: 0;
  z-index: 100;
  overflow: auto;
  background: var(--sheet-bg);
}
.song-wrapper.is-fullscreen .song-sheet {
  font-size: 1.2em;
}
.standalone.print .song-wrapper {
  break-after: page;
}
.standalone.print .song-wrapper:last-child {
  break-after: auto;
}
@media print {
  .standalone {
    --sheet-bg: white !important;
    --sheet-fg: black !important;
    --sheet-chord: var(--chord-light, #1f78a8) !important;
  }
  .song-wrapper {
    break-after: page;
  }
  .song-wrapper:last-child {
    break-after: auto;
  }
}
</style>
