<script setup lang="ts">
// Settings > Your account > Delete my account. Shows what goes with the account (libraries only you
// use) and what stays (organizations shared with others), then deletes it after your password.
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api, type DeletionPlan } from '../lib/api'
import { useAppStore } from '../stores/app'
import Icon from './Icon.vue'

const app = useAppStore()
const router = useRouter()
const open = ref(false)
const plan = ref<DeletionPlan | null>(null)
const loadError = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)

async function start() {
  open.value = true
  plan.value = null
  loadError.value = error.value = password.value = ''
  try {
    plan.value = await api.deletionPlan()
  } catch (e) {
    loadError.value = e instanceof Error ? e.message : String(e)
  }
}

function close() {
  if (!busy.value) open.value = false
}

async function confirmDelete() {
  error.value = ''
  busy.value = true
  try {
    await api.deleteMe(password.value)
    // Signed out: this also clears what was saved on the device for offline use (App.vue).
    if (app.info) app.info.user = null
    app.libraries = []
    app.songs = []
    open.value = false
    router.replace({ name: 'login' })
    app.notify('Your account was deleted')
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    busy.value = false
  }
}

const onKey = (e: KeyboardEvent) => e.key === 'Escape' && open.value && close()
onMounted(() => document.addEventListener('keydown', onKey))
onBeforeUnmount(() => document.removeEventListener('keydown', onKey))
</script>

<template>
  <div class="field delete-account">
    <span class="label">Delete my account</span>
    <div><button type="button" class="btn danger" @click="start">Delete my account</button></div>
    <small class="muted">Removes your account and anything only you use. You'll be asked to confirm first.</small>
  </div>

  <div v-if="open" class="install-overlay" @click.self="close">
    <form class="panel delete-account-dialog" role="dialog" aria-modal="true" aria-labelledby="delete-account-title"
      @submit.prevent="confirmDelete">
      <h2 id="delete-account-title">
        Delete your account?
        <span class="spacer"></span>
        <button type="button" class="dark-button" aria-label="Close" @click="close"><Icon name="xmark" /></button>
      </h2>
      <p v-if="loadError" class="error-text">{{ loadError }}</p>
      <p v-else-if="!plan" class="muted">Checking what goes with your account…</p>
      <template v-else-if="plan.blockers.length">
        <p>Your account can't be deleted yet:</p>
        <ul class="delete-blockers">
          <li v-for="b in plan.blockers" :key="b">{{ b }}</li>
        </ul>
        <div class="row"><button type="button" class="btn secondary" @click="close">OK</button></div>
      </template>
      <template v-else>
        <p>This signs you out everywhere and can't be undone.</p>
        <div v-if="plan.delete_orgs.length" class="delete-section">
          <b>Deleted with your account</b>, with all their songs, sets, files and teams:
          <ul>
            <li v-for="o in plan.delete_orgs" :key="o.id + o.name">
              {{ o.name }}<template v-if="o.libraries.length && !(o.libraries.length === 1 && o.libraries[0] === o.name)">
                ({{ o.libraries.join(', ') }})</template>
            </li>
          </ul>
        </div>
        <div v-if="plan.leave_orgs.length" class="delete-section">
          <b>Kept for the other people in them</b>, and you're removed:
          <ul>
            <li v-for="o in plan.leave_orgs" :key="o.id">{{ o.name }}</li>
          </ul>
        </div>
        <p class="muted small-print">Export anything you want to keep first, from the Libraries page.</p>
        <label class="label" for="delete-password">Your password</label>
        <input id="delete-password" v-model="password" class="text-input" type="password"
          autocomplete="current-password" required />
        <p v-if="error" class="error-text">{{ error }}</p>
        <div class="row">
          <button type="submit" class="btn danger" :disabled="busy || !password">Delete my account</button>
          <button type="button" class="btn secondary" :disabled="busy" @click="close">Cancel</button>
        </div>
      </template>
    </form>
  </div>
</template>

<style>
.delete-account {
  margin-top: 20px;
}

.delete-account-dialog {
  width: 100%;
  max-width: 460px;
  padding: 20px 22px 18px;
  box-shadow: var(--shadow-pop);
  flex: none;
  gap: 6px;
}

.delete-account-dialog h2 {
  font-size: 18px;
  padding: 0 0 6px;
}

.delete-account-dialog p {
  margin: 6px 0;
  line-height: 1.45;
}

.delete-account-dialog ul {
  margin: 4px 0 8px;
  padding-left: 20px;
}

.delete-section {
  line-height: 1.45;
}

.delete-account-dialog .row {
  margin-top: 10px;
}
</style>
