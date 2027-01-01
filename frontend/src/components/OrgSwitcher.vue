<script setup lang="ts">
// The organization picker at the right of the top bar, beside the profile circle (hosted app). Someone can belong to several organizations,
// like two churches or a private one of their own, and works in one at a time: its libraries, sets
// and teams. Site admins also see the organizations they don't belong to. "New organization" makes
// one with them as owner and a first library, then switches to it.
import { computed, nextTick, ref } from 'vue'
import { api } from '../lib/api'
import type { Org } from '../lib/types'
import { useAppStore } from '../stores/app'
import { useSetStore } from '../stores/set'
import Icon from './Icon.vue'

const app = useAppStore()
const set = useSetStore()
const open = ref(false)
const creating = ref(false)
const newName = ref('')
const busy = ref(false)
const nameInput = ref<HTMLInputElement | null>(null)

const mine = computed(() => app.orgs.filter((o) => o.member !== false))
const others = computed(() => app.orgs.filter((o) => o.member === false))
const label = computed(() => app.org?.name || 'No organization')
const ROLE_TEXT: Record<Org['role'], string> = { owner: 'Owner', admin: 'Admin', member: 'Member' }

function close() {
  open.value = false
  creating.value = false
  newName.value = ''
}

/** The Set panel holds songs from the organization it was built in, so it starts empty in another. */
function leaveSetBehind(): boolean {
  if (set.dirty && set.entries.length) {
    if (!confirm("Switching organizations clears the set you haven't saved. Switch anyway?")) return false
  }
  set.clear()
  return true
}

async function pick(o: Org) {
  if (o.id === app.orgId) return close()
  if (!leaveSetBehind()) return
  close()
  try {
    await app.switchOrg(o.id)
  } catch (e) {
    app.fail(e)
  }
}

async function startCreate() {
  creating.value = true
  await nextTick()
  nameInput.value?.focus()
}

async function create() {
  const name = newName.value.trim()
  if (!name || busy.value) return
  if (!leaveSetBehind()) return
  busy.value = true
  try {
    const made = await api.createOrg(name)
    close()
    app.orgId = made.id
    await app.loadLibraries()
    app.notify(`Made ${made.name}. You're its owner.`)
  } catch (e) {
    app.fail(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div v-if="!app.isLocal && app.user && app.orgsLoaded" id="org-switcher" class="org-switcher" :class="{ open }">
    <button
      id="org-switcher-button"
      class="org-switcher-button"
      :aria-expanded="open"
      aria-haspopup="true"
      :title="label"
      @click="open ? close() : (open = true)"
    >
      <span class="org-switcher-name">{{ label }}</span>
      <Icon name="chevronDown" class="org-switcher-chevron" />
    </button>
    <div v-if="open" class="org-switcher-backdrop" @click="close"></div>
    <div v-if="open" id="org-switcher-menu" class="menu-popover org-switcher-menu" role="menu">
      <div class="org-switcher-heading">Your organizations</div>
      <button
        v-for="o in mine"
        :key="o.id"
        class="org-switcher-item"
        :class="{ current: o.id === app.orgId }"
        role="menuitemradio"
        :aria-checked="o.id === app.orgId"
        @click="pick(o)"
      >
        <span class="org-switcher-check"><Icon v-if="o.id === app.orgId" name="check" /></span>
        <span class="org-switcher-item-name">{{ o.name }}</span>
        <span class="org-switcher-role">{{ ROLE_TEXT[o.role] }}</span>
      </button>
      <p v-if="!mine.length" class="org-switcher-empty">You're not in an organization yet.</p>
      <template v-if="others.length">
        <div class="org-switcher-heading">Other organizations (site admin)</div>
        <div class="org-switcher-others">
          <button
            v-for="o in others"
            :key="o.id"
            class="org-switcher-item"
            :class="{ current: o.id === app.orgId }"
            role="menuitemradio"
            :aria-checked="o.id === app.orgId"
            @click="pick(o)"
          >
            <span class="org-switcher-check"><Icon v-if="o.id === app.orgId" name="check" /></span>
            <span class="org-switcher-item-name">{{ o.name }}</span>
          </button>
        </div>
      </template>
      <div class="org-switcher-divider"></div>
      <form v-if="creating" class="org-switcher-new" @submit.prevent="create">
        <label for="org-switcher-new-name">New organization</label>
        <input
          id="org-switcher-new-name"
          ref="nameInput"
          v-model="newName"
          class="text-input"
          maxlength="255"
          placeholder="Name, like My songs or Hope Church"
          @keydown.esc="close"
        />
        <p class="org-switcher-hint">You'll be its owner, with a library to start. Your other organizations stay as they are.</p>
        <div class="row">
          <button type="submit" class="btn small" :disabled="!newName.trim() || busy">Create</button>
          <button type="button" class="btn secondary small" @click="creating = false">Cancel</button>
        </div>
      </form>
      <button v-else id="org-switcher-new" @click="startCreate"><Icon name="plus" />New organization</button>
    </div>
  </div>
</template>

<style>
.org-switcher {
  position: relative;
  min-width: 0;
  display: flex;
}

.org-switcher-button {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
  max-width: 260px;
  height: 34px;
  padding: 0 10px 0 12px;
  border: 1px solid rgba(255, 255, 255, 0.18);
  border-radius: var(--radius);
  background: rgba(255, 255, 255, 0.06);
  color: var(--header-text);
  font: inherit;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
}

.org-switcher-button:hover,
.org-switcher.open .org-switcher-button {
  background: rgba(255, 255, 255, 0.14);
}

.org-switcher-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.org-switcher-chevron {
  flex: none;
  width: 11px;
  height: 11px;
  opacity: 0.75;
}

/* Closes the menu on a tap or click anywhere else. */
.org-switcher-backdrop {
  position: fixed;
  inset: 0;
  z-index: 19;
}

.org-switcher-menu {
  width: 300px;
  max-width: calc(100vw - 24px);
}

.org-switcher-heading {
  padding: 8px 10px 4px;
  color: var(--text-2);
  font-size: 12px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.03em;
}

.org-switcher-menu .org-switcher-item {
  white-space: normal;
}

.org-switcher-check {
  flex: none;
  width: 16px;
  display: flex;
  color: var(--accent);
}

.org-switcher-menu .org-switcher-check .icon {
  color: var(--accent);
}

.org-switcher-item-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.org-switcher-item.current .org-switcher-item-name {
  font-weight: 600;
}

.org-switcher-role {
  color: var(--text-2);
  font-size: 12px;
  font-weight: 400;
}

/* A site admin can see many organizations; the list scrolls instead of running off the page. */
.org-switcher-others {
  display: flex;
  flex-direction: column;
  max-height: 220px;
  overflow-y: auto;
}

.org-switcher-empty {
  margin: 4px 10px 6px;
  color: var(--text-2);
  font-size: 13px;
}

.org-switcher-divider {
  height: 1px;
  margin: 6px 0;
  background: var(--border);
}

.org-switcher-new {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 4px 6px 6px;
}

.org-switcher-new label {
  font-size: 13px;
  font-weight: 600;
}

/* The popover's plain-button look would otherwise win over the form's real buttons. */
.org-switcher-menu .org-switcher-new .btn {
  background: var(--accent);
  color: var(--on-accent);
  border: 1px solid transparent;
  border-radius: var(--radius);
  min-height: 32px;
  padding: 0 12px;
  justify-content: center;
  font-size: 13px;
  font-weight: 600;
}

.org-switcher-menu .org-switcher-new .btn:disabled {
  opacity: 0.45;
}

.org-switcher-menu .org-switcher-new .btn.secondary {
  background: var(--surface);
  color: var(--text);
  border-color: var(--border-strong);
  font-weight: 500;
}

.org-switcher-hint {
  margin: 0;
  color: var(--text-2);
  font-size: 12px;
}

@media (max-width: 900px) {
  /* The menu spans the top bar (#header is its containing block), so it never runs off a phone. */
  .org-switcher {
    flex: 0 1 auto;
    position: static;
  }
  .org-switcher .org-switcher-menu.menu-popover {
    top: calc(100% + 4px);
    left: 12px;
    right: 12px;
    width: auto;
    max-width: none;
  }
  .org-switcher-button {
    max-width: 100%;
    height: 32px;
    padding: 0 8px 0 10px;
    font-size: 13px;
  }
}
</style>
