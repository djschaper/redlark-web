<script setup lang="ts">
// Settings > Page turner: which keys a Bluetooth page turner sends, picked from the common pairs or
// learned by pressing the pedal. Pressing any key here shows what it is and what it would do, so
// people can find out what their pedal sends.
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  customKeys,
  isModifierOnly,
  keyLabel,
  keyName,
  keysFor,
  turnDirection,
  turnerKeys,
  type TurnerKeys,
} from '../lib/pageTurner'

const mode = computed({ get: () => turnerKeys.value, set: (v: TurnerKeys) => (turnerKeys.value = v) })
const keys = computed(() => keysFor(turnerKeys.value, customKeys.value))

// Learning a key: the next key pressed (not a lone Shift or Ctrl) becomes the pedal's. Esc cancels.
const learning = ref<'' | 'next' | 'prev'>('')
// The last key pressed on this page, and what it would do.
const lastKey = ref('')

function learn(which: 'next' | 'prev') {
  learning.value = learning.value === which ? '' : which
}

function typing(el: Element | null): boolean {
  return !!el?.closest('input:not([type="button"]):not([type="checkbox"]):not([type="color"]), textarea, select, [contenteditable="true"]')
}

// The key just learned doesn't also press the button that has focus when it comes back up (Space).
let swallowUp = ''

function onKeyUp(e: KeyboardEvent) {
  if (!swallowUp || e.key !== swallowUp) return
  swallowUp = ''
  e.preventDefault()
  e.stopPropagation()
}

function onKey(e: KeyboardEvent) {
  if (isModifierOnly(e)) return
  if (learning.value) {
    e.preventDefault()
    e.stopPropagation()
    swallowUp = e.key
    if (e.key !== 'Escape') {
      const name = keyName(e)
      const other = learning.value === 'next' ? 'prev' : 'next'
      customKeys.value = {
        ...customKeys.value,
        // One key can't turn both ways: learning it for one direction takes it off the other.
        [other]: customKeys.value[other] === name ? '' : customKeys.value[other],
        [learning.value]: name,
      }
    }
    learning.value = ''
    return
  }
  if (typing(document.activeElement)) return
  lastKey.value = keyName(e)
  // Keep a pedal from scrolling the page or pressing a button while trying it.
  if (turnDirection(e, turnerKeys.value, customKeys.value)) {
    e.preventDefault()
    swallowUp = e.key
  }
}

const lastAction = computed(() => {
  if (!lastKey.value) return ''
  const k = keys.value
  if (lastKey.value === k.next) return 'turns to the next page'
  if (lastKey.value === k.prev) return 'turns to the previous page'
  return turnerKeys.value === 'off' ? 'does nothing (page turner off)' : "isn't a page turner key here"
})

onMounted(() => {
  window.addEventListener('keydown', onKey, true)
  window.addEventListener('keyup', onKeyUp, true)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKey, true)
  window.removeEventListener('keyup', onKeyUp, true)
})
</script>

<template>
  <div class="field page-turner-setting">
    <span class="label" id="page-turner-label">Page turner</span>
    <div class="segmented" role="group" aria-labelledby="page-turner-label">
      <button type="button" :aria-pressed="mode === 'page'" @click="mode = 'page'">Page Down / Up</button>
      <button type="button" :aria-pressed="mode === 'updown'" @click="mode = 'updown'">Down / Up arrows</button>
      <button type="button" :aria-pressed="mode === 'sideways'" @click="mode = 'sideways'">Right / Left arrows</button>
      <button type="button" :aria-pressed="mode === 'custom'" @click="mode = 'custom'">My own keys</button>
      <button type="button" :aria-pressed="mode === 'off'" @click="mode = 'off'">Off</button>
    </div>
    <div v-if="mode === 'custom'" class="turner-learn">
      <div class="turner-learn-row">
        <span>Next page</span>
        <kbd v-if="customKeys.next">{{ keyLabel(customKeys.next) }}</kbd>
        <span v-else class="muted">Not set</span>
        <button type="button" class="btn secondary" :aria-pressed="learning === 'next'" @click="learn('next')">
          {{ learning === 'next' ? 'Press the pedal…' : 'Learn' }}
        </button>
      </div>
      <div class="turner-learn-row">
        <span>Previous page</span>
        <kbd v-if="customKeys.prev">{{ keyLabel(customKeys.prev) }}</kbd>
        <span v-else class="muted">Not set</span>
        <button type="button" class="btn secondary" :aria-pressed="learning === 'prev'" @click="learn('prev')">
          {{ learning === 'prev' ? 'Press the pedal…' : 'Learn' }}
        </button>
      </div>
    </div>
    <p class="turner-try" aria-live="polite">
      <template v-if="learning">Press the pedal (or key) for the {{ learning === 'next' ? 'next' : 'previous' }} page. Esc cancels.</template>
      <template v-else-if="lastKey"><kbd>{{ keyLabel(lastKey) }}</kbd> {{ lastAction }}</template>
      <template v-else>Press a pedal to see which key it sends.</template>
    </p>
    <small class="muted">Most Bluetooth page turners connect as a keyboard: pair yours in your device's Bluetooth
      settings. On a song, the pedal turns a page at a time and, at the end of a song from the set, goes on to the next
      one. In Fit it moves a whole song. With the arrows picked, they turn pages instead of changing the key or the song.
      Saved on this device.</small>
  </div>
</template>

<style>
/* Five choices wrap onto a second row on a phone. */
.page-turner-setting .segmented {
  flex-wrap: wrap;
}

.turner-learn {
  margin-top: 10px;
  display: grid;
  gap: 8px;
}

.turner-learn-row {
  display: flex;
  align-items: center;
  gap: 10px;
}

.turner-learn-row > span:first-child {
  min-width: 7.5em;
}

.turner-learn-row .btn {
  margin-left: auto;
}

.page-turner-setting kbd {
  display: inline-block;
  padding: 2px 8px;
  border: 1px solid var(--border-strong);
  border-bottom-width: 2px;
  border-radius: var(--radius);
  background: var(--surface-2);
  color: var(--text);
  font: 600 13px var(--font);
}

.turner-try {
  margin: 10px 0 4px;
  min-height: 1.6em;
  font-size: 14px;
}

@media (max-width: 700px) {
  .turner-learn-row .btn {
    margin-left: 0;
  }
}
</style>
