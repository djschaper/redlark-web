<script setup lang="ts">
// How to install Redlark: the browser's own Install prompt where there is one, the steps otherwise.
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { canPrompt, installPlatform, installed, promptInstall } from '../lib/install'
import Icon from './Icon.vue'

const emit = defineEmits<{ close: [] }>()
const platform = installPlatform()
const title = computed(() => (installed.value ? 'Redlark is installed' : 'Install Redlark'))

async function install() {
  if (await promptInstall()) emit('close')
}

const onKey = (e: KeyboardEvent) => e.key === 'Escape' && emit('close')
onMounted(() => document.addEventListener('keydown', onKey))
onBeforeUnmount(() => document.removeEventListener('keydown', onKey))
</script>

<template>
  <div class="install-overlay" @click.self="emit('close')">
    <div class="panel install-dialog" role="dialog" aria-modal="true" aria-labelledby="install-title">
      <h2 id="install-title">
        <img src="/icon-192.png" alt="" width="36" height="36" />
        {{ title }}
        <span class="spacer"></span>
        <button class="dark-button" aria-label="Close" @click="emit('close')"><Icon name="xmark" /></button>
      </h2>
      <p v-if="installed">You're using the installed app. Your songs and recent sets are kept on this device, so they open with no signal.</p>
      <template v-else>
        <p>
          Redlark opens from your home screen like any other app, and keeps your songs and recent sets on the
          device so they open with no signal.
        </p>
        <button v-if="canPrompt" class="btn install-now" @click="install"><Icon name="download" /> Install</button>
        <ol v-else-if="platform === 'ios'" class="install-steps">
          <li>
            <span class="step-icon"><Icon name="arrowUpFromBracket" /></span>
            <span>Tap the <b>Share</b> button in Safari's toolbar.</span>
          </li>
          <li>
            <span class="step-icon"><Icon name="squarePlus" /></span>
            <span>Scroll down and tap <b>Add to Home Screen</b>.</span>
          </li>
          <li>
            <span class="step-icon"><Icon name="mobileScreen" /></span>
            <span>Tap <b>Add</b>, then open Redlark from your home screen.</span>
          </li>
        </ol>
        <ol v-else-if="platform === 'android'" class="install-steps">
          <li>
            <span class="step-icon"><Icon name="bars" /></span>
            <span>Open your browser's menu (the three dots in Chrome).</span>
          </li>
          <li>
            <span class="step-icon"><Icon name="mobileScreen" /></span>
            <span>Tap <b>Install app</b> or <b>Add to Home screen</b>.</span>
          </li>
        </ol>
        <p v-else class="muted">
          In Chrome or Edge, use the install button at the right of the address bar, or <b>Install Redlark</b> in the
          browser's menu. On an iPhone or iPad, open Redlark in Safari and use <b>Share</b>, then
          <b>Add to Home Screen</b>.
        </p>
        <p class="muted small-print">Open the installed app once while you have signal, so it can save your sets.</p>
      </template>
    </div>
  </div>
</template>

<style>
.install-overlay {
  position: fixed;
  inset: 0;
  z-index: 60;
  background: rgba(10, 14, 20, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}

.install-dialog {
  width: 100%;
  max-width: 420px;
  padding: 20px 22px 18px;
  box-shadow: var(--shadow-pop);
  flex: none;
}

.install-dialog h2 {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 18px;
  padding: 0 0 8px;
}

.install-dialog h2 img {
  border-radius: 50%;
}

.install-dialog p {
  margin: 8px 0;
  line-height: 1.45;
}

.install-now {
  margin: 10px 0 6px;
}

.install-steps {
  list-style: none;
  margin: 12px 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.install-steps li {
  display: flex;
  align-items: center;
  gap: 12px;
  line-height: 1.4;
}

.step-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  min-width: 34px;
  border-radius: var(--radius);
  background: var(--accent-soft);
  color: var(--accent-text);
  font-size: 16px;
}

.small-print {
  font-size: 13px;
}
</style>
