<script setup lang="ts">
// Feedback sent from the app, for site admins: newest first, marked done once dealt with.
import { computed, onMounted, ref, watch } from 'vue'
import Icon from '../components/Icon.vue'
import { api } from '../lib/api'
import type { FeedbackItem, FeedbackKind } from '../lib/types'
import { useAppStore } from '../stores/app'

const app = useAppStore()
const status = ref<'open' | 'resolved' | 'all'>('open')
const items = ref<FeedbackItem[]>([])
const openCount = ref(0)
const loading = ref(false)
const error = ref('')
const isAdmin = computed(() => !!app.user?.is_admin)

const KIND_LABELS: Record<FeedbackKind, string> = {
  bug: 'Problem',
  idea: 'Idea',
  question: 'Question',
  other: 'Other',
}

async function load() {
  if (!isAdmin.value) return
  loading.value = true
  error.value = ''
  try {
    const data = await api.feedback(status.value)
    items.value = data.items
    openCount.value = data.open
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    loading.value = false
  }
}

async function setResolved(item: FeedbackItem, resolved: boolean) {
  try {
    await api.resolveFeedback(item.id, resolved)
    await load()
  } catch (e) {
    app.fail(e)
  }
}

function when(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

onMounted(load)
watch(status, load)
</script>

<template>
  <div class="form-page feedback-page">
    <div class="panel">
      <h2>Feedback</h2>
      <p v-if="!isAdmin" class="muted">Only site admins can read feedback.</p>
      <template v-else>
        <div class="feedback-toolbar">
          <div class="segmented" role="group" aria-label="Show">
            <button type="button" :aria-pressed="status === 'open'" @click="status = 'open'">
              Open<span v-if="openCount" class="count-pill">{{ openCount }}</span>
            </button>
            <button type="button" :aria-pressed="status === 'resolved'" @click="status = 'resolved'">Done</button>
            <button type="button" :aria-pressed="status === 'all'" @click="status = 'all'">All</button>
          </div>
        </div>
        <p v-if="error" class="error-text">{{ error }}</p>
        <div v-else-if="loading && !items.length" class="loader"></div>
        <p v-else-if="!items.length" class="muted">
          {{ status === 'open' ? 'Nothing waiting. New feedback shows up here.' : 'No feedback here yet.' }}
        </p>
        <ul v-else class="feedback-list">
          <li v-for="item in items" :key="item.id" class="feedback-item" :class="{ done: item.resolved_at }">
            <div class="feedback-meta">
              <span class="feedback-kind" :class="item.kind">{{ KIND_LABELS[item.kind] ?? item.kind }}</span>
              <span class="feedback-from">{{ item.user?.name || 'Deleted account' }}</span>
              <a v-if="item.user" class="muted" :href="`mailto:${item.user.email}`">{{ item.user.email }}</a>
              <span class="spacer"></span>
              <span class="muted">{{ when(item.created_at) }}</span>
            </div>
            <p class="feedback-message">{{ item.message }}</p>
            <div class="feedback-meta small muted">
              <span v-if="item.page">Page {{ item.page }}</span>
              <span v-if="item.app_version">Version {{ item.app_version }}</span>
              <span v-if="item.user_agent" class="feedback-agent" :title="item.user_agent">{{ item.user_agent }}</span>
              <span class="spacer"></span>
              <button v-if="!item.resolved_at" class="btn small secondary" type="button" @click="setResolved(item, true)">
                <Icon name="check" /> Mark done
              </button>
              <button v-else class="btn small secondary" type="button" @click="setResolved(item, false)">Open again</button>
            </div>
          </li>
        </ul>
      </template>
    </div>
  </div>
</template>

<style>
.feedback-toolbar {
  margin-bottom: 16px;
}

.count-pill {
  margin-left: 6px;
  padding: 0 6px;
  border-radius: 999px;
  background: var(--accent);
  color: var(--on-accent);
  font-size: 11px;
  font-weight: 600;
}

.feedback-list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.feedback-item {
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 12px 14px;
}

.feedback-item.done {
  opacity: 0.7;
}

.feedback-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 12px;
  font-size: 13px;
}

.feedback-meta.small {
  font-size: 12px;
}

.feedback-from {
  font-weight: 600;
}

.feedback-kind {
  padding: 1px 8px;
  border-radius: 999px;
  background: var(--bg);
  color: var(--text-2);
  font-size: 12px;
  font-weight: 600;
}

.feedback-kind.bug {
  background: var(--warn-soft);
  color: var(--warn-text);
}

.feedback-kind.idea {
  background: var(--accent-soft);
  color: var(--accent-text);
}

.feedback-message {
  margin: 8px 0;
  white-space: pre-wrap;
  line-height: 1.45;
}

.feedback-agent {
  max-width: 320px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
