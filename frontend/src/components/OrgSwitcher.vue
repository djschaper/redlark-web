<script setup lang="ts">
// The organization picker at the right of the top bar, beside the profile circle (hosted app). It's
// only there for someone in more than one organization, like two churches or a private one of their
// own, who works in one at a time: its libraries, sets and teams. Site admins also see the
// organizations they don't belong to. Making, renaming, leaving and deleting them is on the
// Organizations page (from the menu), which the picker links to.
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import type { Org } from '../lib/types'
import { useAppStore } from '../stores/app'
import { useSetStore } from '../stores/set'
import Icon from './Icon.vue'

const app = useAppStore()
const set = useSetStore()
const router = useRouter()
const open = ref(false)

const mine = computed(() => app.orgs.filter((o) => o.member !== false))
const others = computed(() => app.orgs.filter((o) => o.member === false))
// Someone in one organization has nothing to pick (a site admin can still open the others).
const shown = computed(() => !app.isLocal && !!app.user && app.orgsLoaded && (mine.value.length > 1 || others.value.length > 0))
const label = computed(() => app.org?.name || 'Pick an organization')
const ROLE_TEXT: Record<Org['role'], string> = { owner: 'Owner', admin: 'Admin', member: 'Member' }

function close() {
  open.value = false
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

function manage() {
  close()
  router.push('/organizations')
}
</script>

<template>
  <div v-if="shown" id="org-switcher" class="org-switcher" :class="{ open }">
    <button
      id="org-switcher-button"
      class="org-switcher-button"
      :aria-expanded="open"
      aria-haspopup="true"
      :title="label"
      @click="open = !open"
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
      <button id="org-switcher-manage" @click="manage"><Icon name="gear" />Manage organizations</button>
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
