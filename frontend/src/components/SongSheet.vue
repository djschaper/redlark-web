<script setup lang="ts">
// The one song renderer: live preview, print/PDF and exported HTML all use this component.
// The live preview leaves out the title block and the copyright footer (details=false): the app's
// toolbar shows the title, tempo, time and capo there. Print, PDF and exports keep them.
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { capoChord, type CapoChords } from '../lib/capo'
import { transposeChord, transpositionChange } from '../lib/chords'
import { planFit } from '../lib/fit'
import type { Segment, SongPayload, SongSection, ViewMode } from '../lib/types'

const props = withDefaults(
  defineProps<{
    song: SongPayload
    targetKey?: string
    mode?: ViewMode
    columns?: boolean // flow sections into as many columns as fit
    maxColumns?: number
    /** Fixed content width in px (print/PDF), instead of measuring the on-screen container. */
    fitWidth?: number
    /** Shrink or grow the text so the whole song shows at once in the parent's box (no scrolling). */
    fit?: boolean
    /** Chords in the highlight colour, --sheet-chord (the theme blue unless the page sets it). */
    highlightChords?: boolean
    /** The title, authors, key, tempo, time and capo block and the copyright footer (exports keep them). */
    details?: boolean
    /** Live preview: a capo on this fret shows the shapes to play (lib/capo.ts), in --capo-chord. */
    capo?: number
    /** With a capo: the capo chords only, or the chords as they sound after them, in brackets. */
    capoChords?: CapoChords
  }>(),
  {
    targetKey: '',
    mode: 'chords',
    columns: true,
    maxColumns: 4,
    fitWidth: 0,
    fit: false,
    highlightChords: false,
    details: true,
    capo: 0,
    capoChords: 'capo',
  },
)

const key = computed(() => props.targetKey || props.song.key)

// Flow sections into as many columns as fit, each as wide as the widest section.
const root = ref<HTMLElement | null>(null)
const cols = ref(1)
const measuring = ref(false)
const GAP = 40
let observer: ResizeObserver | null = null

async function measure() {
  if (props.fit) return measureFit()
  if (!props.columns || !root.value) return
  measuring.value = true
  await nextTick()
  const content = root.value.querySelector('.song-content') as HTMLElement | null
  if (content) {
    const widest = Math.max(1, ...[...content.querySelectorAll<HTMLElement>('.section')].map((el) => el.scrollWidth + (parseFloat(getComputedStyle(el).marginLeft) || 0)))
    const width = props.fitWidth || content.clientWidth
    cols.value = Math.max(1, Math.min(props.maxColumns, Math.floor((width + GAP) / (widest + GAP))))
  }
  measuring.value = false
}

// Fit layout: measure once at a reference size, plan columns and scale, then check and shrink if needed.
// Only the song content (lyrics, chords, section labels) is resized; the title, key, tempo, capo
// and footer, when shown, keep their standard size, and the content gets the space left between them.
const REF_PX = 16
const fitPx = ref(0)
const fitBox = ref({ height: 0, content: 0 })
let fitRun = 0

function outerHeight(el: Element | null): number {
  if (!(el instanceof HTMLElement)) return 0
  const cs = getComputedStyle(el)
  return el.offsetHeight + (parseFloat(cs.marginTop) || 0) + (parseFloat(cs.marginBottom) || 0)
}

async function measureFit() {
  const el = root.value
  const box = el?.parentElement
  if (!el || !box) return
  const run = ++fitRun
  const boxHeight = box.clientHeight
  if (!boxHeight || !box.clientWidth) return // hidden (a tab that isn't showing)
  fitBox.value = { height: boxHeight, content: 0 }
  fitPx.value = REF_PX
  measuring.value = true
  await nextTick()
  if (run !== fitRun) return
  const cs = getComputedStyle(el)
  const padY = (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0)
  const content = el.querySelector('.song-content') as HTMLElement | null
  if (!content) {
    measuring.value = false
    return
  }
  const blocks = [...content.querySelectorAll<HTMLElement>('.section')].map((s) => ({
    width: s.offsetWidth + (parseFloat(getComputedStyle(s).marginLeft) || 0),
    height: outerHeight(s),
  }))
  // The header and footer don't scale, so the song content gets whatever height they leave
  // (all of it in the live preview, which has neither).
  const fixed = outerHeight(el.querySelector('.song-details')) + outerHeight(el.querySelector('.song-footer'))
  const gap = parseFloat(getComputedStyle(content).columnGap) || REF_PX * 2
  const width = content.clientWidth
  const height = Math.max(1, boxHeight - padY - fixed)
  const plan = planFit({ blocks, header: 0, footer: 0, gap, width, height, minScale: 0.3, maxScale: 3 })
  measuring.value = false

  // Fonts don't scale exactly linearly, so render, check for overflow, and step down until it fits.
  // The columns' height cap gets a little more slack each round, so a section that came out
  // slightly taller than planned doesn't push the song into an extra column.
  let scale = plan.scale
  for (let i = 0; i < 12; i++) {
    const remaining = Math.floor(height) - 1
    const cap = Math.ceil(plan.columnHeight * scale * (1.02 + 0.03 * i)) + 2
    fitPx.value = Math.round(REF_PX * scale * 100) / 100
    fitBox.value = { height: boxHeight, content: Math.max(1, Math.min(remaining, cap)) }
    await nextTick()
    if (run !== fitRun) return
    const over = content.scrollWidth > content.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1
    if (!over || scale <= 0.3) break
    scale *= 0.96
  }
}

const fitStyle = computed(() => (props.fit && fitPx.value ? { height: `${fitBox.value.height}px` } : {}))
const contentStyle = computed(() => {
  if (!props.fit || !fitPx.value) return {}
  const style: Record<string, string> = { fontSize: `${fitPx.value}px` }
  if (!measuring.value && fitBox.value.content) style.height = `${fitBox.value.content}px`
  return style
})

onMounted(() => {
  measure()
  if (typeof ResizeObserver !== 'undefined' && root.value?.parentElement) {
    observer = new ResizeObserver(() => measure())
    observer.observe(root.value.parentElement)
  }
})
onBeforeUnmount(() => observer?.disconnect())
watch(
  () => [props.song, props.mode, props.targetKey, props.columns, props.maxColumns, props.fitWidth, props.fit, props.details, props.capo, props.capoChords],
  measure,
)
const change = computed(() => transpositionChange(props.song.key, key.value))

const sections = computed<SongSection[]>(() =>
  props.mode === 'lyrics' ? props.song.lyrics_sections : props.song.sections,
)

const metaLine = computed(() => {
  const parts: string[] = []
  if (props.song.tempo) parts.push(`Tempo - ${props.song.tempo}`)
  if (props.song.time_sig) parts.push(`Time - ${props.song.time_sig}`)
  return parts.join(' | ')
})

const COMMENT_RE = /(\([^)]+\))/g

const capoOn = computed(() => props.mode === 'chords' && props.capo > 0)

/** A chord as shown: the chord (the capo shape when a capo is on), the chord as it sounds when
 *  both are shown, and the v1 padding after it (two spaces, four when no lyric is under it). */
function chordParts(seg: Segment): { chord: string; sounds: string; pad: string } {
  if (!seg.chord) return { chord: ' ', sounds: '', pad: '' }
  const sounding = change.value ? transposeChord(seg.chord, change.value) : seg.chord
  const pad = seg.lyric ? '  ' : '    '
  if (!capoOn.value) return { chord: sounding, sounds: '', pad }
  const shape = capoChord(sounding, props.capo)
  return { chord: shape, sounds: props.capoChords === 'both' ? ` (${sounding})` : '', pad }
}

function lyricParts(text: string): { text: string; comment: boolean }[] {
  return text
    .split(COMMENT_RE)
    .filter((t) => t !== '')
    .map((t) => ({ text: t, comment: /^\(.*\)$/.test(t) }))
}

function hasChords(line: { segments: Segment[] }): boolean {
  return line.segments.some((s) => s.chord)
}
</script>

<template>
  <article
    ref="root"
    class="song-sheet"
    :class="{
      lyrics: mode === 'lyrics',
      columns: !fit && columns && cols > 1,
      measuring,
      fit,
      'highlight-chords': highlightChords,
      'no-details': !details,
      'capo-on': capoOn,
    }"
    :style="[{ '--cols': cols }, fitStyle]"
  >
    <header v-if="details" class="song-details">
      <div class="song-title-block">
        <h1 class="song-name">{{ song.title }}</h1>
        <div class="song-author">{{ song.author }}</div>
      </div>
      <div v-if="mode === 'chords'" class="key-tempo">
        <div class="song-key" v-if="key">Key - {{ key }}</div>
        <div class="song-tempo">{{ metaLine }}</div>
        <div class="song-tempo" v-if="song.capo">Capo {{ song.capo }}</div>
      </div>
    </header>

    <div class="song-content" :style="contentStyle">
      <section
        v-for="(section, si) in sections"
        :key="si"
        class="section"
        :class="{ indented: section.indented }"
      >
        <div class="section-title" v-if="section.label">{{ section.label }}</div>
        <template v-for="(line, li) in section.lines" :key="li">
          <div v-if="line.kind === 'comment'" class="line comment-line">{{ line.segments[0]?.lyric }}</div>
          <div v-else-if="mode === 'lyrics' || !hasChords(line)" class="line lyric-only">
            <template v-for="(part, pi) in lyricParts(line.segments.map((s) => s.lyric).join(''))" :key="pi">
              <span v-if="part.comment" class="comment">{{ part.text }}</span>
              <template v-else>{{ part.text }}</template>
            </template>
          </div>
          <div v-else class="line">
            <span
              v-for="(seg, gi) in line.segments"
              :key="gi"
              class="chord-lyric"
            ><span class="chord">{{ chordParts(seg).chord }}<span v-if="chordParts(seg).sounds" class="chord-sounds">{{ chordParts(seg).sounds }}</span>{{ chordParts(seg).pad }}</span><span class="lyric"><template
                v-for="(part, pi) in lyricParts(seg.lyric)"
                :key="pi"
              ><span v-if="part.comment" class="comment">{{ part.text }}</span><template v-else>{{ part.text }}</template></template></span></span>
          </div>
        </template>
      </section>
    </div>

    <footer class="song-footer" v-if="details && (song.copyright || song.ccli)">
      {{ song.copyright }}<template v-if="song.ccli"> | CCLI {{ song.ccli }}</template>
    </footer>
  </article>
</template>

<style>
.song-sheet {
  font-family: Verdana, Arial, Helvetica, sans-serif;
  color: var(--sheet-fg, #000);
  background: var(--sheet-bg, #fff);
  padding: 8px 12px;
  box-sizing: border-box;
}

.song-details {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}

.song-name {
  font-size: x-large;
  font-weight: bold;
  margin: 0;
}

.song-author,
.song-tempo {
  font-size: small;
}

.key-tempo {
  text-align: right;
  min-width: 170px;
  flex-shrink: 0;
}

.song-key {
  font-size: medium;
  font-weight: bold;
}

.song-content {
  padding-bottom: 10px;
}

/* Screen: sections flow into balanced columns (count computed in measure()). */
.song-sheet.columns .song-content {
  column-count: var(--cols);
  column-gap: 40px;
}

.song-sheet.columns .line,
.song-sheet.measuring .line {
  flex-wrap: nowrap;
}

.song-sheet.measuring .section {
  width: max-content;
}

.section {
  display: block;
  padding-top: 30px;
  break-inside: avoid;
  padding-left: 10px;
}

.section.indented {
  margin-left: 30px;
}

.section-title {
  font-style: italic;
  font-size: small;
}

.line {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
}

.chord-lyric {
  display: inline-flex;
  flex-direction: column;
  white-space: pre;
}

.chord {
  font-weight: bold;
}

/* Settings > Chord color. The app's accent follows light and dark; exported pages set --sheet-chord. */
.song-sheet.highlight-chords .chord {
  color: var(--sheet-chord, var(--accent, #1f78a8));
}

/* A capo on (live preview): the shapes to play in another color than the usual chords, as a
   reminder to put the capo on. The chords as they sound, when shown too, keep the usual color. */
.song-sheet.capo-on .chord {
  color: var(--capo-chord, #b35a00);
}

.song-sheet .chord-sounds {
  font-weight: normal;
  font-size: 0.85em;
  color: var(--sheet-fg, #000);
}

.song-sheet.highlight-chords .chord-sounds {
  color: var(--sheet-chord, var(--accent, #1f78a8));
}

/* Keep chords that have no lyric under them on the chord row. */
.lyric:empty::after {
  content: '\00a0';
}

.lyric-only {
  white-space: pre-wrap;
  display: block;
}

.comment,
.comment-line {
  font-style: italic;
  font-size: small;
}

.song-sheet.lyrics .section {
  padding-top: 18px;
}

.song-sheet.lyrics .line {
  font-size: 1.05em;
  line-height: 1.45;
}

.song-footer {
  text-align: center;
  font-size: xx-small;
  margin-top: 16px;
  break-inside: avoid;
}

/* Fit layout: SongSheet sets the font size on .song-content only, so the title, key, tempo,
   capo and footer keep their standard size. Inside the content everything is in em so it scales
   with that font size; sections fill columns top to bottom and never wrap their lines. */
.song-sheet.fit {
  overflow: hidden;
}

.song-sheet.fit .section-title,
.song-sheet.fit .comment,
.song-sheet.fit .comment-line {
  font-size: 0.8125em;
}

.song-sheet.fit .song-content {
  display: flex;
  flex-direction: column;
  flex-wrap: wrap;
  align-content: flex-start;
  align-items: flex-start;
  column-gap: 2em;
  padding-bottom: 0;
}

.song-sheet.fit.measuring .song-content {
  flex-wrap: nowrap;
}

.song-sheet.fit .section {
  width: max-content;
  padding-top: 1.25em;
  padding-left: 0.5em;
}

.song-sheet.fit.lyrics .section {
  padding-top: 0.9em;
}

.song-sheet.fit .section.indented {
  margin-left: 1.5em;
}

.song-sheet.fit .line {
  flex-wrap: nowrap;
}

.song-sheet.fit .lyric-only {
  white-space: pre;
}

@media (max-width: 600px) {
  .song-details {
    flex-direction: column;
  }
  .key-tempo {
    text-align: left;
    min-width: 0;
  }
  .section {
    padding-left: 0;
  }
  .section.indented {
    margin-left: 16px;
  }
}

@media print {
  .song-sheet {
    break-after: page;
    padding: 0;
  }
  .song-sheet:last-child {
    break-after: auto;
  }
}
</style>
