<script setup lang="ts">
// The A to Z bar down the left side of the song list (away from the add buttons on the right). Tap a letter, or slide a finger or the mouse along
// the bar, to jump to the songs starting with that letter; a bubble shows the letter while sliding.
// Letters with no songs are dimmed and jump to the next letter that has some. With the keyboard,
// the bar is one stop: arrow keys step through the letters and typing a letter jumps to it.
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { barLabels, letterAt, LETTERS, type Letter } from '../lib/alphabet'

const props = defineProps<{ present: ReadonlySet<Letter> }>()
const emit = defineEmits<{ pick: [letter: Letter] }>()

const bar = ref<HTMLElement>()
const height = ref(0)
const labels = computed(() => barLabels(height.value))

// The letter last picked (for the keyboard and screen readers), and where the finger is while sliding.
const current = ref<Letter>('A')
const sliding = ref(false)
const bubbleY = ref(0)

let observer: ResizeObserver | undefined
onMounted(() => {
  if (!bar.value) return
  height.value = bar.value.clientHeight
  observer = new ResizeObserver(() => (height.value = bar.value?.clientHeight ?? 0))
  observer.observe(bar.value)
})
onBeforeUnmount(() => observer?.disconnect())

function pick(letter: Letter, touch = false) {
  if (letter === current.value && sliding.value) return
  current.value = letter
  emit('pick', letter)
  // A light tick under the finger for each letter that has songs (phones that support it).
  if (touch && props.present.has(letter)) navigator.vibrate?.(4)
}

function pickAt(e: PointerEvent) {
  const rect = bar.value!.getBoundingClientRect()
  const y = Math.min(Math.max(e.clientY - rect.top, 0), rect.height)
  bubbleY.value = y
  pick(letterAt(y / rect.height), e.pointerType === 'touch')
}

function down(e: PointerEvent) {
  if (e.button !== 0) return
  // Keep the page and the list from scrolling or selecting text while the finger slides.
  e.preventDefault()
  bar.value!.setPointerCapture(e.pointerId)
  sliding.value = false
  pickAt(e)
  sliding.value = true
}

function move(e: PointerEvent) {
  if (sliding.value) pickAt(e)
}

function up() {
  sliding.value = false
}

function key(e: KeyboardEvent) {
  const i = LETTERS.indexOf(current.value)
  let next: Letter | undefined
  if (e.key === 'ArrowDown' || e.key === 'ArrowRight') next = LETTERS[Math.min(i + 1, LETTERS.length - 1)]
  else if (e.key === 'ArrowUp' || e.key === 'ArrowLeft') next = LETTERS[Math.max(i - 1, 0)]
  else if (e.key === 'Home') next = LETTERS[0]
  else if (e.key === 'End') next = LETTERS[LETTERS.length - 1]
  else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
    const k = e.key.toUpperCase()
    next = (LETTERS as readonly string[]).includes(k) ? (k as Letter) : /[0-9]/.test(k) ? '#' : undefined
  }
  if (!next) return
  e.preventDefault()
  pick(next)
}
</script>

<template>
  <div
    ref="bar"
    class="alphabet-bar"
    :class="{ sliding }"
    role="slider"
    tabindex="0"
    aria-label="Jump to songs starting with a letter"
    aria-orientation="vertical"
    :aria-valuemin="0"
    :aria-valuemax="LETTERS.length - 1"
    :aria-valuenow="LETTERS.indexOf(current)"
    :aria-valuetext="current === '#' ? 'Numbers and symbols' : current"
    @pointerdown="down"
    @pointermove="move"
    @pointerup="up"
    @pointercancel="up"
    @lostpointercapture="up"
    @keydown="key"
  >
    <span
      v-for="(l, i) in labels"
      :key="i"
      class="alphabet-letter"
      :class="{ dot: l === '•', empty: l !== '•' && !present.has(l as Letter), on: sliding && l === current }"
      aria-hidden="true"
    >{{ l }}</span>
    <div v-if="sliding" class="alphabet-bubble" :class="{ empty: !present.has(current) }" :style="{ top: `${bubbleY}px` }" aria-hidden="true">
      {{ current }}
    </div>
  </div>
</template>

<style>
.alphabet-bar {
  position: absolute;
  top: 2px;
  bottom: 2px;
  left: 0;
  width: 20px;
  display: flex;
  flex-direction: column;
  align-items: stretch;
  padding: 2px 0;
  box-sizing: border-box;
  border-radius: 999px;
  touch-action: none;
  user-select: none;
  -webkit-user-select: none;
  -webkit-touch-callout: none;
  cursor: pointer;
  outline: none;
  z-index: 2;
  transition: background-color 0.12s;
}

.alphabet-bar:hover,
.alphabet-bar.sliding {
  background: var(--surface-2);
}

.alphabet-bar:focus-visible {
  box-shadow: 0 0 0 3px var(--focus-ring);
}

.alphabet-letter {
  flex: 1 1 0;
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 10.5px;
  font-weight: 650;
  line-height: 1;
  color: var(--accent-text);
}

.alphabet-letter.dot {
  font-size: 8px;
  color: var(--text-3);
}

.alphabet-letter.empty {
  color: var(--text-3);
  font-weight: 500;
}

.alphabet-letter.on {
  color: var(--accent);
  font-size: 12px;
}

/* The big letter beside the finger while sliding. */
.alphabet-bubble {
  position: absolute;
  left: 30px;
  width: 44px;
  height: 44px;
  margin-top: -22px;
  border-radius: 50%;
  background: var(--accent);
  color: #fff;
  box-shadow: var(--shadow-pop);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 22px;
  font-weight: 700;
  pointer-events: none;
}

.alphabet-bubble.empty {
  background: var(--text-3);
}

@media (max-width: 900px) {
  .alphabet-bar {
    width: 24px;
  }
  .alphabet-letter {
    font-size: 11px;
  }
}
</style>
