<script setup lang="ts">
// What's new: recent changes from CHANGELOG.md, newest first. Opening it clears the dot on the menu.
import { onMounted, ref } from 'vue'
import { changelog, formatDay, markSeen } from '../lib/whatsNew'

// How many of the newest changes to label New: those added since this page was last opened.
const fresh = ref(0)
onMounted(() => (fresh.value = markSeen()))

// Where each day's changes start, counting from the newest change, to label the first `fresh`.
const starts: number[] = []
let count = 0
for (const day of changelog) {
  starts.push(count)
  count += day.changes.length
}
</script>

<template>
  <div class="form-page whats-new">
    <div class="panel">
      <h2>What's new</h2>
      <section v-for="(day, i) in changelog" :key="day.date" class="whats-new-day">
        <h3>{{ formatDay(day.date) }}</h3>
        <ul>
          <li v-for="(change, j) in day.changes" :key="j">
            <span v-if="starts[i] + j < fresh" class="new-badge">New</span>
            <strong v-if="change.title">{{ change.title }}</strong>
            {{ change.text }}
          </li>
        </ul>
      </section>
    </div>
  </div>
</template>

<style>
.whats-new-day:first-of-type h3 {
  margin-top: 0;
  padding-top: 0;
  border-top: 0;
}

.whats-new-day ul {
  margin: 0;
  padding: 0 0 0 18px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  line-height: 1.5;
}

.whats-new-day li::marker {
  color: var(--text-3);
}

.whats-new-day strong {
  font-weight: 600;
}

.new-badge {
  display: inline-block;
  margin-right: 6px;
  padding: 1px 7px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent-text);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.02em;
  text-transform: uppercase;
  vertical-align: 1px;
}
</style>
