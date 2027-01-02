<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api, printHtml, saveBlob } from '../lib/api'
import { capoChords } from '../lib/capo'
import { parseKey, transposeChord } from '../lib/chords'
import { useFullscreen } from '../lib/fullscreen'
import { drawerProgress, edgeSwipeOpens, startsAtEdge } from '../lib/edgeSwipe'
import { customKeys, pageTurn, turnDirection, turnerKeys, type Row, type ScrollView } from '../lib/pageTurner'
import { dragOffset, lockAxis, swipeStep } from '../lib/swipe'
import type { Attachment, ExportFormat } from '../lib/types'
import { useAppStore } from '../stores/app'
import { usePreviewStore } from '../stores/preview'
import { useSetStore } from '../stores/set'
import AudioBar from './AudioBar.vue'
import Icon from './Icon.vue'
import SetDrawer from './SetDrawer.vue'
import SheetMusic from './SheetMusic.vue'
import SongSheet from './SongSheet.vue'
import SongToolbar from './SongToolbar.vue'

const app = useAppStore()
const preview = usePreviewStore()
const set = useSetStore()
const router = useRouter()
const busy = ref(false)
const windowEl = ref<HTMLElement | null>(null)
// Ctrl+F goes full screen only when a song is showing and the panel is visible (not a hidden tab).
const fs = useFullscreen(windowEl, {
  shortcutTarget: () =>
    preview.song && windowEl.value?.getClientRects().length ? windowEl.value : null,
})

// Attachments: an audio player when the song has recordings, and a switch to its sheet music (PDF).
const audioFiles = computed(() => (preview.song?.attachments ?? []).filter((a) => a.kind === 'audio'))
const pdfFiles = computed(() => (preview.song?.attachments ?? []).filter((a) => a.kind === 'pdf'))
const showSheet = ref(false)
watch(
  () => preview.song?.id,
  () => (showSheet.value = false),
)
// The library the song is in. A song found by searching all libraries can be in another one:
// it can be viewed, printed and exported here, but it's edited from its own library.
const songLibrary = computed(() => preview.libraryId || app.libraryId)
const otherLibrary = computed(() =>
  songLibrary.value === app.libraryId ? null : (app.libraries.find((l) => l.id === songLibrary.value) ?? null),
)
const fileUrl = (a: Attachment) => api.attachmentUrl(songLibrary.value, a.id)

const info = computed(() => {
  const s = preview.song
  if (!s) return ''
  const summary = app.songs.find((x) => x.id === s.id)
  return summary?.last_set ? `Last set: "${summary.last_set}"` : ''
})

async function doExport(format: ExportFormat) {
  const s = preview.song
  if (!s) return
  busy.value = true
  try {
    saveBlob(await api.exportSong(songLibrary.value, s.id, format, preview.key, app.view))
  } catch (e) {
    app.fail(e)
  } finally {
    busy.value = false
  }
}

async function doPrint() {
  const s = preview.song
  if (!s) return
  try {
    const html = await api.exportText(songLibrary.value, {
      format: 'html',
      mode: app.view,
      items: [{ song_id: s.id, key: preview.key }],
      combine: true,
      print_layout: true,
    })
    printHtml(html)
  } catch (e) {
    app.fail(e)
  }
}

// Previewing a song from the set: step through the set without leaving the preview.
const setIndex = computed(() =>
  preview.setUid === null ? -1 : set.entries.findIndex((e) => e.uid === preview.setUid),
)

function goSet(delta: number) {
  goTo(setIndex.value + delta)
}

function goTo(index: number) {
  const e = set.entries[index]
  if (!e) return
  set.selectedUid = e.uid
  preview.show(e.songId, { key: e.key, setUid: e.uid, libraryId: e.libraryId })
  windowEl.value?.querySelector('.sheet-scroll')?.scrollTo(0, 0)
}

// Left/right arrows step through the set, unless focus is somewhere that uses the arrow keys itself.
const ARROW_ROLES = new Set([
  'textbox', 'searchbox', 'combobox', 'listbox', 'slider', 'spinbutton', 'menu', 'menubar',
  'radiogroup', 'radio', 'tablist', 'tab', 'tree', 'treegrid', 'grid',
])

function usesArrowKeys(el: Element | null): boolean {
  for (let node = el; node && node !== document.body; node = node.parentElement) {
    if (node instanceof HTMLInputElement) {
      return !['button', 'submit', 'reset', 'checkbox', 'file', 'image', 'color'].includes(node.type)
    }
    if (node instanceof HTMLTextAreaElement || node instanceof HTMLSelectElement) return true
    if (node instanceof HTMLMediaElement) return true // the audio player seeks with the arrow keys
    if (node instanceof HTMLElement && node.isContentEditable) return true
    const role = node.getAttribute('role')
    if (role && ARROW_ROLES.has(role)) return true
  }
  return false
}

// A dialog (Send feedback, Install) is open: keys are its own.
function inDialog(el: Element | null): boolean {
  return !!el?.closest('[role="dialog"], dialog') || !!document.querySelector('[aria-modal="true"]:not(.set-drawer)')
}

// Up/down arrows transpose the previewed song a semitone (chords view only, like the key picker).
function transpose(delta: number) {
  const key = parseKey(preview.key)
  if (!key) return
  preview.changeKey(transposeChord(key, delta))
}

// A Bluetooth page turner (it types as a keyboard): a page of the song at a time, then on through the
// set. The keys are picked in Settings (lib/pageTurner.ts). Fit and sheet music don't scroll here, so
// each press moves a whole song. A page turns at once, so the eye finds the top of the new page.
function scrollView(): { el: HTMLElement; view: ScrollView } | null {
  if (showSheet.value && pdfFiles.value.length) return null
  const el = windowEl.value?.querySelector<HTMLElement>('.sheet-scroll')
  if (!el || app.layout === 'fit') return null
  const box = el.getBoundingClientRect()
  const rows: Row[] = []
  for (const r of el.querySelectorAll<HTMLElement>('.song-content .line, .song-content .section-title')) {
    const b = r.getBoundingClientRect()
    if (!b.height) continue
    const top = b.top - box.top + el.scrollTop
    rows.push({ top, bottom: top + b.height, heading: r.classList.contains('section-title') })
  }
  return { el, view: { scrollTop: el.scrollTop, clientHeight: el.clientHeight, scrollHeight: el.scrollHeight, rows } }
}

function turnPage(dir: -1 | 1) {
  const found = scrollView()
  const turn = pageTurn(dir, found?.view ?? null, canGo)
  if (turn?.kind === 'scroll') found?.el.scrollTo({ top: turn.top, behavior: 'instant' })
  else if (turn?.kind === 'song') goSet(turn.step)
}

function onKey(e: KeyboardEvent) {
  if (e.defaultPrevented) return
  const turn = turnDirection(e, turnerKeys.value, customKeys.value)
  if (turn) {
    if (!preview.song || !windowEl.value?.getClientRects().length) return // nothing shown / panel hidden
    if (drawerOpen.value || usesArrowKeys(document.activeElement) || inDialog(document.activeElement)) return
    e.preventDefault()
    if (!e.repeat) turnPage(turn) // a pedal held down turns one page, not a flurry
    return
  }
  const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: 1, ArrowDown: -1 }[e.key]
  if (!step) return
  if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return
  if (!preview.song || !windowEl.value?.getClientRects().length) return // nothing shown / panel hidden
  if (usesArrowKeys(document.activeElement)) return
  if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
    if (setIndex.value < 0) return // not previewing from the set
    e.preventDefault()
    goSet(step)
  } else {
    if (app.view !== 'chords' || !parseKey(preview.key)) return
    e.preventDefault()
    transpose(step)
  }
}

// Swiping sideways on the song (touch or pen) steps through the set too: the song follows the finger
// and the next one slides in. Up and down still scroll, two fingers still zoom, and the audio player
// and toolbar sit outside the swipe area. Off while the page is pinch-zoomed, so panning works.
const swipeEl = ref<HTMLElement | null>(null)
const dragX = ref(0)
const dragging = ref(false)
const slideIn = ref<'' | 'from-right' | 'from-left'>('')
const zoomed = ref(false)
let gesture: { id: number; x: number; y: number; t: number; axis: 'x' | 'y' | null } | null = null
let pendingSlide: '' | 'from-right' | 'from-left' = ''

const canGo = (step: -1 | 1) => setIndex.value >= 0 && !!set.entries[setIndex.value + step]

function endGesture() {
  gesture = null
  dragging.value = false
  dragX.value = 0
}

function onPointerDown(e: PointerEvent) {
  if (e.pointerType === 'mouse') return // a mouse drag selects text
  if (edge) return // swiping in from the screen's edge opens the set's songs instead
  if (!e.isPrimary) return endGesture() // a second finger: zooming, not swiping
  if (setIndex.value < 0 || zoomed.value || pendingSlide) return
  if ((e.target as Element | null)?.closest('input, select, textarea, [contenteditable]')) return
  gesture = { id: e.pointerId, x: e.clientX, y: e.clientY, t: e.timeStamp, axis: null }
}

function onPointerMove(e: PointerEvent) {
  const g = gesture
  if (!g || e.pointerId !== g.id) return
  const dx = e.clientX - g.x
  if (!g.axis) {
    g.axis = lockAxis(dx, e.clientY - g.y)
    if (g.axis === 'y') return void (gesture = null) // a scroll: leave it to the browser
    if (g.axis !== 'x') return
    try {
      swipeEl.value?.setPointerCapture(e.pointerId)
    } catch {
      // the pointer may already be gone
    }
    dragging.value = true
  }
  dragX.value = dragOffset(dx, canGo)
}

function onPointerUp(e: PointerEvent) {
  const g = gesture
  if (!g || e.pointerId !== g.id) return
  gesture = null
  if (g.axis !== 'x') return
  const width = swipeEl.value?.clientWidth || window.innerWidth
  const step = swipeStep({ dx: e.clientX - g.x, ms: e.timeStamp - g.t, width })
  if (step && canGo(step)) {
    // Keep the old song where the finger left it until the next one is ready, then slide that in.
    pendingSlide = step === 1 ? 'from-right' : 'from-left'
    goSet(step)
  } else {
    endGesture() // snaps back
  }
}

watch(
  () => [preview.loading, preview.setUid, preview.song?.id] as const,
  () => {
    if (!pendingSlide || preview.loading) return
    slideIn.value = pendingSlide
    pendingSlide = ''
    endGesture()
  },
)

// Full screen: the set's songs in a list that slides in from the left, opened by its button or, on a
// touch screen, by swiping in from the left edge of the screen. Picking a song opens it there.
const drawerOpen = ref(false)
const drawerPull = ref<number | null>(null)
const listButton = ref<HTMLElement | null>(null)
const hasDrawer = computed(() => fs.active.value && set.entries.length > 0)
let edge: { id: number; x: number; y: number; t: number; axis: 'x' | 'y' | null } | null = null

function openDrawer() {
  drawerOpen.value = true
}

function closeDrawer() {
  const inside = windowEl.value?.querySelector('.set-drawer')?.contains(document.activeElement)
  drawerOpen.value = false
  if (inside) listButton.value?.focus({ preventScroll: true })
}

function pickFromDrawer(index: number) {
  goTo(index)
  closeDrawer()
}

watch(hasDrawer, (has) => {
  if (!has) {
    drawerOpen.value = false
    endEdge()
  }
})

const drawerWidth = () => windowEl.value?.querySelector<HTMLElement>('.set-drawer')?.offsetWidth || 300

function endEdge() {
  edge = null
  drawerPull.value = null
}

function onEdgeDown(e: PointerEvent) {
  if (e.pointerType === 'mouse' || !e.isPrimary || !hasDrawer.value || drawerOpen.value || zoomed.value) return
  const left = windowEl.value?.getBoundingClientRect().left ?? 0
  if (!startsAtEdge(e.clientX - left)) return
  edge = { id: e.pointerId, x: e.clientX, y: e.clientY, t: e.timeStamp, axis: null }
}

function onEdgeMove(e: PointerEvent) {
  const g = edge
  if (!g || e.pointerId !== g.id) return
  const dx = e.clientX - g.x
  if (!g.axis) {
    g.axis = lockAxis(dx, e.clientY - g.y)
    if (g.axis === 'y' || (g.axis === 'x' && dx < 0)) return endEdge() // a scroll, or back off the edge
    if (g.axis !== 'x') return
    try {
      windowEl.value?.setPointerCapture(e.pointerId)
    } catch {
      // the pointer may already be gone
    }
  }
  drawerPull.value = drawerProgress(dx, drawerWidth())
}

function onEdgeUp(e: PointerEvent) {
  const g = edge
  if (!g || e.pointerId !== g.id) return
  const opens = g.axis === 'x' && edgeSwipeOpens({ dx: e.clientX - g.x, ms: e.timeStamp - g.t, drawerWidth: drawerWidth() })
  endEdge()
  if (opens) openDrawer()
}

const updateZoom = () => (zoomed.value = (window.visualViewport?.scale ?? 1) > 1.01)

onMounted(() => {
  document.addEventListener('keydown', onKey)
  window.visualViewport?.addEventListener('resize', updateZoom)
  updateZoom()
})
onBeforeUnmount(() => {
  document.removeEventListener('keydown', onKey)
  window.visualViewport?.removeEventListener('resize', updateZoom)
})

function edit() {
  if (preview.song) router.push({ name: 'edit-song', params: { id: preview.song.id } })
}
</script>

<template>
  <div id="preview" class="panel">
    <span v-if="busy || preview.loading" class="mini-loader preview-loader" aria-label="Loading"></span>
    <div
      id="preview-window"
      ref="windowEl"
      :class="{ dark: app.dark, 'is-fullscreen': fs.active.value, 'has-drawer': hasDrawer }"
      @pointerdown.capture="onEdgeDown"
      @pointermove="onEdgeMove"
      @pointerup="onEdgeUp"
      @pointercancel="endEdge"
    >
      <template v-if="preview.song">
        <nav v-if="setIndex >= 0" class="set-nav" aria-label="Songs in the set">
          <button
            v-if="hasDrawer"
            ref="listButton"
            class="set-list-btn"
            title="Songs in the set"
            aria-label="Songs in the set"
            :aria-expanded="drawerOpen"
            @click="openDrawer"
          >
            <Icon name="list" />
          </button>
          <button title="Previous song in set" :disabled="setIndex === 0" @click="goSet(-1)">
            <Icon name="chevronLeft" />
          </button>
          <span class="set-nav-label">
            <b>{{ setIndex + 1 }} / {{ set.entries.length }}</b>
            <span class="set-nav-title">{{ set.entries[setIndex].title }}</span>
          </span>
          <button
            title="Next song in set"
            :disabled="setIndex === set.entries.length - 1"
            @click="goSet(1)"
          >
            <Icon name="chevronRight" />
          </button>
        </nav>
        <!-- The song sheet here has no title of its own, so a song opened outside a set gets one up top. -->
        <div v-else class="set-nav song-titlebar">
          <button
            v-if="hasDrawer"
            ref="listButton"
            class="set-list-btn"
            title="Songs in the set"
            aria-label="Songs in the set"
            :aria-expanded="drawerOpen"
            @click="openDrawer"
          >
            <Icon name="list" />
          </button>
          <span class="set-nav-label">
            <span class="set-nav-title">{{ preview.song.title }}</span>
          </span>
        </div>
        <SongToolbar
          :song-key="preview.key"
          :original-key="preview.song.key"
          :info="info"
          :dark="app.dark"
          :mode="app.view"
          :youtube-url="preview.song.youtube_url"
          :can-edit="app.canEdit && !otherLibrary"
          :fullscreen="fs.active.value"
          :has-sheet-music="pdfFiles.length > 0"
          :sheet-music="showSheet && pdfFiles.length > 0"
          can-fit
          :fit="app.layout === 'fit'"
          :tempo="preview.song.tempo"
          :time-sig="preview.song.time_sig"
          :capo="preview.capo"
          @update:capo="(n) => (preview.capo = n)"
          @update:fit="(f) => (app.layout = f ? 'fit' : 'standard')"
          @update:sheet-music="(v) => (showSheet = v)"
          @update:song-key="preview.changeKey"
          @update:dark="(d) => (app.dark = d)"
          @update:mode="(m) => (app.view = m)"
          @print="doPrint"
          @export="doExport"
          @edit="edit"
          @fullscreen="fs.toggle"
        />
        <p v-if="otherLibrary && !fs.active.value" class="preview-library">
          <Icon name="bookOpen" /> In the {{ otherLibrary.name }} library
        </p>
        <AudioBar v-if="audioFiles.length" :files="audioFiles" :url-for="fileUrl" />
        <div
          ref="swipeEl"
          class="swipe-area"
          :class="{ 'can-swipe': setIndex >= 0 && !zoomed }"
          @pointerdown="onPointerDown"
          @pointermove="onPointerMove"
          @pointerup="onPointerUp"
          @pointercancel="endGesture"
        >
          <div
            class="swipe-slide"
            :class="[slideIn, { dragging }]"
            :style="dragX ? { transform: `translateX(${dragX}px)` } : undefined"
            @animationend="slideIn = ''"
          >
            <SheetMusic v-if="showSheet && pdfFiles.length" :files="pdfFiles" :url-for="fileUrl" />
            <div v-else class="sheet-scroll" :class="{ 'fit-layout': app.layout === 'fit' }">
              <SongSheet
                :song="preview.song"
                :target-key="preview.key"
                :mode="app.view"
                :fit="app.layout === 'fit'"
                :highlight-chords="app.highlightChords"
                :details="false"
                :capo="preview.capo"
                :capo-chords="capoChords"
              />
            </div>
          </div>
        </div>
        <SetDrawer
          v-if="hasDrawer"
          :open="drawerOpen"
          :pull="drawerPull"
          :entries="set.entries"
          :current-uid="setIndex >= 0 ? preview.setUid : null"
          :name="set.saveName"
          @close="closeDrawer"
          @pick="pickFromDrawer"
        />
      </template>
      <div v-else class="preview-empty">Select a song to preview it</div>
    </div>
  </div>
</template>

<style>
#preview {
  flex: 1;
  min-width: 0;
  padding: 0;
  position: relative;
}

.preview-loader {
  position: absolute;
  top: 12px;
  right: 12px;
  z-index: 5;
}

#preview-window {
  position: relative;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  background: var(--sheet-bg);
  color: var(--sheet-fg);
}


.preview-library {
  margin: 0;
  padding: 8px 12px 0;
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: var(--text-2);
}

.sheet-scroll {
  flex: 1;
  overflow: auto;
  scrollbar-width: thin;
}

/* Swiping through the set: the browser keeps vertical scrolling and pinch zoom, we get sideways
   moves. Set on the scroller itself, since a scroller doesn't take its parent's touch-action. */
.swipe-area {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.swipe-area.can-swipe,
.swipe-area.can-swipe .sheet-scroll {
  touch-action: pan-y pinch-zoom;
}

.swipe-slide {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  transition: transform 0.2s ease;
}

.swipe-slide.dragging {
  transition: none;
}

.swipe-slide.from-right {
  animation: swipe-in-right 0.2s ease-out;
}

.swipe-slide.from-left {
  animation: swipe-in-left 0.2s ease-out;
}

@keyframes swipe-in-right {
  from {
    transform: translateX(48px);
    opacity: 0.3;
  }
}

@keyframes swipe-in-left {
  from {
    transform: translateX(-48px);
    opacity: 0.3;
  }
}

@media (prefers-reduced-motion: reduce) {
  .swipe-slide,
  .swipe-slide.from-right,
  .swipe-slide.from-left {
    transition: none;
    animation: none;
  }
}

/* The song starts right under the toolbar: its first section brings its own space above. */
.sheet-scroll .song-sheet {
  padding: 0 24px 16px;
}

/* Fit layout: the song is sized to this box, so it never scrolls, and the margins stay small. */
.sheet-scroll.fit-layout {
  overflow: hidden;
}

.sheet-scroll .song-sheet.fit {
  padding: 0 14px 8px;
}

/* Full screen: the Fullscreen API, or the CSS fallback that covers the window. */
#preview-window.is-fullscreen {
  position: fixed;
  inset: 0;
  z-index: 100;
}

#preview-window:fullscreen {
  position: relative;
}

/* With the set's songs a swipe away, sideways moves anywhere on the screen are ours to follow (the
   swipe in from the left edge), while up and down still scroll and two fingers still zoom. */
#preview-window.has-drawer {
  touch-action: pan-y pinch-zoom;
}

/* Larger text in the standard layout (Fit sets its own size on the song content). */
#preview-window.is-fullscreen .song-sheet {
  font-size: 1.2em;
}

#preview-window.is-fullscreen .song-sheet:not(.fit) {
  padding: 0 24px 12px;
}

.set-nav {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 8px;
  background: var(--surface);
  color: var(--text);
  border-bottom: 1px solid var(--border);
  font-family: var(--font);
}

.set-nav button {
  background: none;
  border: none;
  border-radius: var(--radius);
  color: var(--text-2);
  font-size: 15px;
  width: 36px;
  height: 32px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}

.set-nav button:hover {
  background: var(--hover-bg);
  color: var(--text);
}

.set-nav button:disabled {
  opacity: 0.35;
  cursor: default;
  background: none;
}

.set-nav-label {
  flex: 1;
  min-width: 0;
  display: flex;
  justify-content: center;
  align-items: baseline;
  gap: 8px;
  font-size: 13px;
}

.set-nav-label b {
  /* The song count keeps its full width on one line; the title gives up space instead. */
  flex: none;
  white-space: nowrap;
  font-weight: 500;
  color: var(--text-2);
  font-variant-numeric: tabular-nums;
}

.song-titlebar {
  min-height: 44px;
  box-sizing: border-box;
}

.set-nav-title {
  min-width: 0;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.preview-empty {
  margin: auto;
  color: var(--text-2);
  padding: 20px;
  text-align: center;
  font-family: var(--font);
}

@media (max-width: 900px) {
  .set-nav button {
    width: 44px;
    height: 44px;
    font-size: 18px;
  }
  .sheet-scroll .song-sheet {
    padding: 0 14px 12px;
  }
}
</style>
