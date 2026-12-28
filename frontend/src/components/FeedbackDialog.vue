<script setup lang="ts">
// Send feedback: report a problem or share an idea. Site admins read them on the Feedback page.
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { api } from '../lib/api'
import { feedbackPage } from '../lib/feedback'
import type { FeedbackKind } from '../lib/types'
import { useAppStore } from '../stores/app'
import Icon from './Icon.vue'

const emit = defineEmits<{ close: [] }>()
const app = useAppStore()

const KINDS: { id: FeedbackKind; label: string }[] = [
  { id: 'bug', label: 'Something is wrong' },
  { id: 'idea', label: 'An idea' },
  { id: 'question', label: 'A question' },
  { id: 'other', label: 'Something else' },
]
const MAX = 5000

const kind = ref<FeedbackKind>('bug')
const message = ref('')
const sending = ref(false)
const error = ref('')
const sent = ref(false)
const box = ref<HTMLTextAreaElement | null>(null)

const placeholder = computed(
  () =>
    ({
      bug: 'What happened, and what did you expect? Which song or set, if it matters.',
      idea: 'What would make Redlark better for you?',
      question: 'What would you like to know?',
      other: 'What would you like to tell us?',
    })[kind.value],
)

async function send() {
  if (!message.value.trim() || sending.value) return
  sending.value = true
  error.value = ''
  try {
    await api.sendFeedback({
      kind: kind.value,
      message: message.value.trim(),
      page: feedbackPage.value,
      app_version: app.info?.version ?? '',
    })
    sent.value = true
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    sending.value = false
  }
}

const onKey = (e: KeyboardEvent) => e.key === 'Escape' && emit('close')
onMounted(() => {
  document.addEventListener('keydown', onKey)
  nextTick(() => box.value?.focus())
})
onBeforeUnmount(() => document.removeEventListener('keydown', onKey))
</script>

<template>
  <div class="install-overlay" @click.self="emit('close')">
    <div class="panel install-dialog feedback-dialog" role="dialog" aria-modal="true" aria-labelledby="feedback-title">
      <h2 id="feedback-title">
        Send feedback
        <span class="spacer"></span>
        <button class="dark-button" aria-label="Close" @click="emit('close')"><Icon name="xmark" /></button>
      </h2>
      <template v-if="sent">
        <p>Thanks, your message was sent. It helps make Redlark better.</p>
        <div class="feedback-actions">
          <button class="btn" type="button" @click="emit('close')">Done</button>
        </div>
      </template>
      <form v-else @submit.prevent="send">
        <p class="muted">Report a problem, share an idea or ask a question.</p>
        <div class="segmented feedback-kinds" role="group" aria-label="What kind of feedback">
          <button v-for="k in KINDS" :key="k.id" type="button" :aria-pressed="kind === k.id" @click="kind = k.id">
            {{ k.label }}
          </button>
        </div>
        <div class="field">
          <label class="label" for="feedback-message">Message</label>
          <textarea
            id="feedback-message"
            ref="box"
            v-model="message"
            class="text-input"
            rows="6"
            :maxlength="MAX"
            :placeholder="placeholder"
            required
          ></textarea>
          <small class="muted">Sent with your name and email, the page you're on and the app version, so we can follow up.</small>
        </div>
        <p v-if="error" class="error-text">{{ error }}</p>
        <div class="feedback-actions">
          <button class="btn secondary" type="button" @click="emit('close')">Cancel</button>
          <button class="btn" type="submit" :disabled="sending || !message.trim()">
            {{ sending ? 'Sending…' : 'Send' }}
          </button>
        </div>
      </form>
    </div>
  </div>
</template>

<style>
.feedback-dialog {
  max-width: 480px;
}

.feedback-dialog form {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.feedback-dialog textarea {
  resize: vertical;
  min-height: 120px;
  font: inherit;
}

.feedback-kinds {
  flex-wrap: wrap;
  align-self: flex-start;
  margin: 4px 0 8px;
}

.feedback-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 8px;
}
</style>
