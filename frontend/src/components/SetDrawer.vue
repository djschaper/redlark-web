<script setup lang="ts">
// The set's songs in a list that slides in from the left, over the full screen song. Tap a song to
// open it. It closes with the X, a tap beside it, Esc, or a swipe back to the left.
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { drawerProgress, edgeSwipeOpens } from '../lib/edgeSwipe'
import { lockAxis } from '../lib/swipe'
import type { SetEntry } from '../stores/set'
import Icon from './Icon.vue'

const props = defineProps<{
  open: boolean
  entries: SetEntry[]
  currentUid: number | null
  name?: string
  // While a finger pulls the list in from the screen's edge: how much of it shows (0 to 1).
  pull?: number | null
}>()

const emit = defineEmits<{ close: []; pick: [index: number] }>()

const panelEl = ref<HTMLElement | null>(null)
const listEl = ref<HTMLElement | null>(null)

// Swiping the open list back to the left closes it.
const closeDrag = ref<number | null>(null)
let gesture: { id: number; x: number; y: number; t: number; axis: 'x' | 'y' | null } | null = null

const progress = computed(() => {
  if (props.pull != null) return props.pull
  if (closeDrag.value != null) return closeDrag.value
  return null
})
const shown = computed(() => props.open || progress.value != null)

const panelStyle = computed(() =>
  progress.value == null ? undefined : { transform: `translateX(${(progress.value - 1) * 100}%)` },
)
const backdropStyle = computed(() =>
  progress.value == null ? undefined : { opacity: String(progress.value) },
)

function onPointerDown(e: PointerEvent) {
  if (e.pointerType === 'mouse' || !e.isPrimary || !props.open) return
  gesture = { id: e.pointerId, x: e.clientX, y: e.clientY, t: e.timeStamp, axis: null }
}

function onPointerMove(e: PointerEvent) {
  const g = gesture
  if (!g || e.pointerId !== g.id) return
  const dx = e.clientX - g.x
  if (!g.axis) {
    g.axis = lockAxis(dx, e.clientY - g.y)
    if (g.axis === 'y') return void (gesture = null) // scrolling the list
    if (g.axis !== 'x') return
    try {
      panelEl.value?.setPointerCapture(e.pointerId)
    } catch {
      // the pointer may already be gone
    }
  }
  const width = panelEl.value?.offsetWidth || 300
  closeDrag.value = drawerProgress(width + dx, width)
}

function onPointerUp(e: PointerEvent) {
  const g = gesture
  if (!g || e.pointerId !== g.id) return
  gesture = null
  if (g.axis !== 'x') return
  const width = panelEl.value?.offsetWidth || 300
  // The same test as opening, mirrored: a drag back past a third of the list, or a quick flick.
  const closes = edgeSwipeOpens({ dx: g.x - e.clientX, ms: e.timeStamp - g.t, drawerWidth: width })
  closeDrag.value = null
  if (closes) emit('close')
}

function onPointerCancel() {
  gesture = null
  closeDrag.value = null
}

// While the list is open it has the keyboard: Esc closes it (before it would leave full screen), up and
// down move between its songs, and the song behind it doesn't change key or song.
function onKey(e: KeyboardEvent) {
  if (!props.open) return
  if (e.key === 'Escape') {
    e.preventDefault()
    e.stopPropagation()
    emit('close')
    return
  }
  if (!['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(e.key)) return
  e.stopPropagation()
  if (e.key !== 'ArrowUp' && e.key !== 'ArrowDown') return
  const buttons = [...(listEl.value?.querySelectorAll<HTMLElement>('.set-drawer-song') ?? [])]
  if (!buttons.length) return
  e.preventDefault()
  const at = buttons.indexOf(document.activeElement as HTMLElement)
  const next = at < 0 ? 0 : Math.min(buttons.length - 1, Math.max(0, at + (e.key === 'ArrowDown' ? 1 : -1)))
  buttons[next].focus()
}

watch(
  () => props.open,
  async (open) => {
    if (open) {
      window.addEventListener('keydown', onKey, true)
      await nextTick()
      const current = listEl.value?.querySelector<HTMLElement>('[aria-current="true"]')
      const first = listEl.value?.querySelector<HTMLElement>('button')
      ;(current ?? first)?.focus({ preventScroll: true })
      current?.scrollIntoView({ block: 'nearest' })
    } else {
      window.removeEventListener('keydown', onKey, true)
    }
  },
  { immediate: true },
)

onBeforeUnmount(() => window.removeEventListener('keydown', onKey, true))
</script>

<template>
  <div
    class="set-drawer-root"
    :class="{ shown, open, dragging: progress != null }"
    :inert="!open"
  >
    <div class="set-drawer-backdrop" :style="backdropStyle" @click="emit('close')"></div>
    <aside
      ref="panelEl"
      class="set-drawer"
      role="dialog"
      aria-modal="true"
      aria-label="Songs in the set"
      :style="panelStyle"
      @pointerdown="onPointerDown"
      @pointermove="onPointerMove"
      @pointerup="onPointerUp"
      @pointercancel="onPointerCancel"
    >
      <header class="set-drawer-head">
        <div class="set-drawer-heading">
          <h2>Set</h2>
          <span v-if="name" class="set-drawer-name">{{ name }}</span>
        </div>
        <button class="set-drawer-close" title="Close" aria-label="Close the set's songs" @click="emit('close')">
          <Icon name="xmark" />
        </button>
      </header>
      <ol ref="listEl" class="set-drawer-list">
        <li v-for="(e, i) in entries" :key="e.uid">
          <button
            class="set-drawer-song"
            :class="{ current: e.uid === currentUid }"
            :aria-current="e.uid === currentUid ? 'true' : undefined"
            @click="emit('pick', i)"
          >
            <span class="set-drawer-num">{{ i + 1 }}</span>
            <span class="set-drawer-title">{{ e.title }}</span>
            <span v-if="e.key" class="set-drawer-key">{{ e.key }}</span>
          </button>
        </li>
      </ol>
    </aside>
  </div>
</template>

<style>
.set-drawer-root {
  position: absolute;
  inset: 0;
  z-index: 20;
  pointer-events: none;
  font-family: var(--font);
}

.set-drawer-root.shown {
  pointer-events: auto;
}

.set-drawer-backdrop {
  position: absolute;
  inset: 0;
  background: rgba(10, 15, 22, 0.4);
  opacity: 0;
  transition: opacity 0.2s ease;
}

.set-drawer-root.open .set-drawer-backdrop {
  opacity: 1;
}

.set-drawer {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  width: min(320px, 85%);
  display: flex;
  flex-direction: column;
  background: var(--surface);
  color: var(--text);
  border-right: 1px solid var(--border);
  box-shadow: 4px 0 24px rgba(0, 0, 0, 0.18);
  transform: translateX(-100%);
  touch-action: pan-y;
  /* Hidden once it has slid away, so it can't be reached while closed. */
  visibility: hidden;
  transition:
    transform 0.22s ease,
    visibility 0s linear 0.22s;
}

.set-drawer-root.shown .set-drawer {
  visibility: visible;
  transition:
    transform 0.22s ease,
    visibility 0s;
}

.set-drawer-root.open .set-drawer {
  transform: translateX(0);
}

/* Following the finger: no easing, so it stays under it. */
.set-drawer-root.dragging .set-drawer,
.set-drawer-root.dragging .set-drawer-backdrop {
  transition: none;
}

.set-drawer-head {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 8px 10px 16px;
  border-bottom: 1px solid var(--border);
}

.set-drawer-heading {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: baseline;
  gap: 8px;
}

.set-drawer-heading h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
}

.set-drawer-name {
  font-size: 13px;
  color: var(--text-2);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.set-drawer-close {
  background: none;
  border: none;
  border-radius: var(--radius);
  color: var(--text-2);
  width: 40px;
  height: 40px;
  font-size: 18px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}

.set-drawer-close:hover {
  background: var(--hover-bg);
  color: var(--text);
}

.set-drawer-list {
  list-style: none;
  margin: 0;
  padding: 6px;
  overflow-y: auto;
  flex: 1;
  scrollbar-width: thin;
  /* Set on the scroller itself, since a scroller doesn't take its parent's touch-action: the list
     scrolls up and down, and a sideways swipe is ours, to close it. */
  touch-action: pan-y;
}

.set-drawer-song {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 12px;
  /* As close as the song list's rows on a phone, so more of the set fits on screen. */
  min-height: 34px;
  padding: 4px 10px;
  border: none;
  border-radius: var(--radius);
  background: none;
  color: var(--text);
  font: inherit;
  font-size: 15px;
  text-align: left;
  cursor: pointer;
}

.set-drawer-song:hover {
  background: var(--hover-bg);
}

.set-drawer-song.current {
  background: var(--accent-soft);
  color: var(--accent-text);
  font-weight: 600;
}

.set-drawer-num {
  width: 1.6em;
  flex-shrink: 0;
  text-align: right;
  color: var(--text-2);
  font-variant-numeric: tabular-nums;
  font-weight: 500;
}

.set-drawer-song.current .set-drawer-num {
  color: inherit;
}

.set-drawer-title {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.set-drawer-key {
  flex-shrink: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--key);
}

@media (prefers-reduced-motion: reduce) {
  .set-drawer,
  .set-drawer-backdrop {
    transition: none;
  }
}
</style>
