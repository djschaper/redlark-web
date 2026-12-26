<script setup lang="ts">
// Song usage report: every song used in the library's dated sets within a range, for reporting to CCLI.
import { computed, ref, watch } from 'vue'
import Icon from './Icon.vue'
import { printHtml, saveBlob } from '../lib/api'
import { formatDate, lastSixMonths, reports, type UsageReport } from '../lib/reports'
import { useAppStore } from '../stores/app'

const app = useAppStore()
const range = lastSixMonths()
const start = ref(range.start)
const end = ref(range.end)
const report = ref<UsageReport | null>(null)
const busy = ref(false)
const datesOk = computed(() => !!start.value && !!end.value && start.value <= end.value)
const missing = computed(() => report.value?.songs.filter((s) => !s.ccli) ?? [])

watch(() => app.libraryId, () => (report.value = null))

async function run<T>(fn: () => Promise<T>): Promise<T | undefined> {
  busy.value = true
  try {
    return await fn()
  } catch (e) {
    app.fail(e)
  } finally {
    busy.value = false
  }
}

async function show() {
  const r = await run(() => reports.usage(app.libraryId, start.value, end.value))
  if (r) report.value = r
}

async function downloadCsv() {
  const f = await run(() => reports.usageCsv(app.libraryId, start.value, end.value))
  if (f) saveBlob(f)
}

async function print() {
  const html = await run(() => reports.usageHtml(app.libraryId, start.value, end.value, app.library?.name || ''))
  if (html) printHtml(html)
}
</script>

<template>
  <section class="usage-report">
    <h3>Song usage</h3>
    <p class="muted">
      Songs used in sets between two dates, with their CCLI numbers, for reporting to CCLI. Each set
      counts on the date picked for it in the Set panel.
    </p>
    <div class="row">
      <label>From <input v-model="start" class="text-input" type="date" :max="end" /></label>
      <label>To <input v-model="end" class="text-input" type="date" :min="start" /></label>
      <button class="btn" :disabled="busy || !datesOk" @click="show">Show report</button>
      <button class="btn secondary" :disabled="busy || !datesOk" @click="downloadCsv">
        <Icon name="fileExport" /> Download CSV
      </button>
      <button class="btn secondary" :disabled="busy || !datesOk" @click="print"><Icon name="print" /> Print</button>
      <span v-if="busy" class="mini-loader"></span>
    </div>

    <template v-if="report">
      <p class="usage-summary">
        {{ report.songs.length }} {{ report.songs.length === 1 ? 'song' : 'songs' }} in {{ report.sets.length }}
        {{ report.sets.length === 1 ? 'set' : 'sets' }}, {{ formatDate(report.start) }} to {{ formatDate(report.end) }}.
        <span class="muted">Digital counts the lyrics as shown on screen at each set.</span>
      </p>

      <div v-if="report.songs.length" class="usage-scroll">
        <table class="data usage-songs">
          <tr>
            <th>CCLI #</th>
            <th>Title</th>
            <th class="col-author">Author</th>
            <th class="num">Sets</th>
            <th class="num col-digital">Digital</th>
            <th class="col-dates">Dates used</th>
          </tr>
          <tr v-for="s in report.songs" :key="s.song_id || s.title">
            <td class="nowrap">
              <span v-if="s.ccli">{{ s.ccli }}</span>
              <span v-else class="error-text">Missing</span>
            </td>
            <td>
              <RouterLink v-if="s.in_library" :to="`/songs/${encodeURIComponent(s.song_id)}/edit`">{{ s.title }}</RouterLink>
              <template v-else>{{ s.title }} <small class="muted">(not in library)</small></template>
            </td>
            <td class="col-author">{{ s.author }}</td>
            <td class="num">{{ s.uses }}</td>
            <td class="num col-digital">{{ s.uses }}</td>
            <td class="muted col-dates">{{ s.dates.map(formatDate).join(', ') }}</td>
          </tr>
        </table>
      </div>
      <p v-else class="muted">No songs were used in sets in this date range.</p>

      <p v-if="missing.length" class="usage-note">
        {{ missing.length }} {{ missing.length === 1 ? 'song has' : 'songs have' }} no CCLI number. Add it on the
        song's edit page, or leave the song out of your report if it's public domain.
      </p>

      <details v-if="report.sets.length" class="usage-details">
        <summary>{{ report.sets.length }} {{ report.sets.length === 1 ? 'set' : 'sets' }} in this range</summary>
        <table class="data">
          <tr v-for="st in report.sets" :key="st.id">
            <td class="nowrap">{{ formatDate(st.date) }}</td>
            <td class="col-set-name">{{ st.name }}</td>
            <td class="muted">{{ st.songs.join(', ') }}</td>
          </tr>
        </table>
      </details>

      <details v-if="report.undated_sets.length" class="usage-details">
        <summary>
          {{ report.undated_sets.length }} {{ report.undated_sets.length === 1 ? 'set has' : 'sets have' }} no date and
          {{ report.undated_sets.length === 1 ? "isn't" : "aren't" }} included. Open one and pick its date to count it.
        </summary>
        <ul>
          <li v-for="n in report.undated_sets" :key="n">{{ n }}</li>
        </ul>
      </details>
    </template>
  </section>
</template>

<style>
.usage-report .row input[type='date'] {
  width: auto;
}

.usage-summary {
  margin: 16px 0 8px;
}

.usage-scroll {
  overflow-x: auto;
}

.usage-songs .col-dates {
  min-width: 12em;
}

/* Phones: drop the columns that repeat (Digital equals Sets; a set's name often is its date). */
@media (max-width: 600px) {
  .usage-songs .col-author,
  .usage-songs .col-digital,
  .usage-details .col-set-name {
    display: none;
  }

  .usage-songs .col-dates {
    min-width: 8em;
  }
}

.usage-songs .num {
  text-align: right;
}

.usage-songs .nowrap,
.usage-details .nowrap {
  white-space: nowrap;
}

.usage-note {
  margin-top: 10px;
}

.usage-details {
  margin-top: 12px;
}

.usage-details summary {
  cursor: pointer;
  color: var(--text);
}

.usage-details ul {
  margin: 6px 0 0 20px;
}
</style>
