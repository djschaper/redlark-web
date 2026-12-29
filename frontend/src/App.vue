<script setup lang="ts">
import { computed, onMounted, ref, watch, watchEffect } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import FeedbackDialog from './components/FeedbackDialog.vue'
import InstallDialog from './components/InstallDialog.vue'
import Icon from './components/Icon.vue'
import NavHeader from './components/NavHeader.vue'
import { desktop } from './lib/desktop'
import { feedbackOpen } from './lib/feedback'
import { installDialogOpen, installed } from './lib/install'
import { useAppStore } from './stores/app'
import { useOfflineStore } from './stores/offline'

const app = useAppStore()
const offline = useOfflineStore()
const route = useRoute()
const router = useRouter()
const ready = ref(false)
// Pages for signing in, which need no account and show no header.
const ACCOUNT_PAGES = new Set(['login', 'verify-email', 'reset-password', 'confirm-email'])
const accountPage = computed(() => ACCOUNT_PAGES.has(String(route.name)))

// Dark mode also on <html>, so the page behind the app, scrollbars and form controls match.
watchEffect(() => {
  document.documentElement.classList.toggle('dark', app.dark)
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', app.dark ? '#0a0e14' : '#1d2838')
})
const error = ref('')

onMounted(async () => {
  try {
    await app.load()
    await router.isReady()
    if (app.needsLogin && !accountPage.value && !route.meta.public)
      router.replace({ name: 'login', query: { next: route.fullPath } })
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    ready.value = true
  }
  offline.start()
  // Desktop app: tell the user about new releases.
  const shell = await desktop()
  const update = shell ? await shell.update_info() : null
  if (update) {
    updateVersion.value = update.version
    updateUrl.value = update.url
  }
})

// Signing in saves the libraries on this device; signing out removes everything saved.
watch(
  () => app.user?.id,
  (id, old) => {
    if (id && id !== old) offline.refresh(true)
    else if (!id && old) offline.clear()
  },
)

// Phones in a browser tab get a one-time hint to install Redlark (it then works offline).
const LS_HINT = 'redlark.installHint'
const hintDismissed = ref(
  (() => {
    try {
      return localStorage.getItem(LS_HINT) === 'dismissed'
    } catch {
      return false
    }
  })(),
)
const phone = window.matchMedia('(pointer: coarse) and (max-width: 900px)').matches
const showInstallHint = computed(
  () => phone && !installed.value && !hintDismissed.value && !!app.user && !app.isLocal && offline.supported && !accountPage.value,
)
function dismissHint() {
  hintDismissed.value = true
  try {
    localStorage.setItem(LS_HINT, 'dismissed')
  } catch {
    /* private mode */
  }
}
const closeInstall = () => (installDialogOpen.value = false)
function openInstall() {
  dismissHint()
  installDialogOpen.value = true
}

const offlineText = computed(() =>
  offline.online
    ? "Can't reach Redlark right now. Showing the sets and songs saved on this device."
    : "You're offline. Showing the sets and songs saved on this device.",
)

const updateUrl = ref('')
const updateVersion = ref('')

async function openUpdate() {
  const shell = await desktop()
  shell?.open_external(updateUrl.value)
}
</script>

<template>
  <div id="app-root" :class="{ dark: app.dark }">
    <NavHeader v-if="!accountPage && !(route.meta.public && !app.user)" />
    <div v-if="updateUrl" class="update-banner">
      Redlark {{ updateVersion }} is available.
      <a href="#" @click.prevent="openUpdate">Download</a>
      <button aria-label="Dismiss" @click="updateUrl = ''">×</button>
    </div>
    <div v-if="offline.showingSaved && app.user && !app.isLocal" class="offline-banner" role="status">
      <Icon name="cloudArrowDown" /> {{ offlineText }}
    </div>
    <div v-else-if="showInstallHint" class="update-banner install-hint">
      Install Redlark to open your sets with no signal.
      <a href="#" @click.prevent="openInstall">How</a>
      <button aria-label="Dismiss" @click="dismissHint">×</button>
    </div>
    <main class="page-content">
      <div v-if="!ready" class="loader"></div>
      <div v-else-if="error" class="panel" style="margin: auto">
        <h2>Can't reach Redlark</h2>
        <p class="error-text">{{ error }}</p>
      </div>
      <RouterView v-else />
    </main>
    <InstallDialog v-if="installDialogOpen" @close="closeInstall" />
    <FeedbackDialog v-if="feedbackOpen" @close="feedbackOpen = false" />
    <div v-if="app.toast" class="toast" :class="{ error: app.toast.error }" @click="app.toast = null">
      {{ app.toast.text }}
    </div>
  </div>
</template>

<style>
.offline-banner {
  background: var(--warn-soft);
  color: var(--warn-text);
  border-bottom: 1px solid var(--border);
  padding: 7px 16px;
  font-size: 13px;
  font-weight: 500;
  display: flex;
  gap: 8px;
  align-items: center;
}
.offline-banner .icon {
  flex: none;
}
.update-banner {
  background: var(--accent-soft);
  color: var(--accent-text);
  border-bottom: 1px solid var(--border);
  padding: 8px 16px;
  display: flex;
  gap: 10px;
  align-items: center;
}
.update-banner a {
  text-decoration: underline;
  font-weight: bold;
}
.update-banner button {
  margin-left: auto;
  background: none;
  border: none;
  color: inherit;
  font-size: 18px;
  cursor: pointer;
}
</style>
