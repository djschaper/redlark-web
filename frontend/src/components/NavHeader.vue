<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { installDialogOpen, installed } from '../lib/install'
import { offlineSupported } from '../lib/offline'
import { useAppStore } from '../stores/app'
import Icon from './Icon.vue'

const app = useAppStore()
const router = useRouter()
const menuOpen = ref(false)
const initial = computed(() => (app.user?.name || app.user?.email || '').trim().charAt(0).toUpperCase())

async function logout() {
  menuOpen.value = false
  await app.logout()
  router.push('/login')
}

function openInstall() {
  menuOpen.value = false
  installDialogOpen.value = true
}

function go(path: string) {
  menuOpen.value = false
  router.push(path)
}
</script>

<template>
  <header id="header" class="menu">
    <h1 id="page-title"><RouterLink to="/"><span class="brand-dot" aria-hidden="true"></span>Redlark</RouterLink></h1>

    <nav id="nav" aria-label="Main">
      <RouterLink class="menu-button" to="/" exact-active-class="active">Songs</RouterLink>
      <RouterLink class="menu-button" to="/sets" active-class="active">Sets</RouterLink>
      <RouterLink class="menu-button" to="/org" active-class="active">Teams</RouterLink>
      <span class="menu-button disabled" title="Coming soon">Records</span>
    </nav>

    <div class="header-right">
      <select
        v-if="app.libraries.length > 1"
        class="library-select"
        v-model="app.libraryId"
        title="Library"
        aria-label="Library"
      >
        <option v-for="lib in app.libraries" :key="lib.id" :value="lib.id">{{ lib.name }}</option>
      </select>
      <div id="profile" :class="{ open: menuOpen }" @mouseleave="menuOpen = false">
        <button
          id="profile-icon"
          :aria-expanded="menuOpen"
          aria-label="Menu"
          @click="menuOpen = !menuOpen"
          @mouseenter="menuOpen = true"
        >
          <span v-if="initial" class="avatar">{{ initial }}</span>
          <Icon v-else name="circleUser" />
        </button>
        <div id="profile-menu">
          <div id="profile-menu-options" class="menu-popover">
            <div v-if="app.user" class="profile-name">{{ app.user.name || app.user.email }}</div>
            <button class="mobile-only" @click="go('/sets')"><Icon name="list" />Sets</button>
            <button class="mobile-only" @click="go('/org')"><Icon name="users" />Teams</button>
            <button id="libraries-button" @click="go('/libraries')"><Icon name="bookOpen" />Libraries</button>
            <button @click="go('/library')"><Icon name="upload" />Import / Export</button>
            <button @click="go('/settings')"><Icon name="gear" />Settings</button>
            <button v-if="!app.isLocal && offlineSupported && !installed" id="install-button" @click="openInstall">
              <Icon name="mobileScreen" />Install app
            </button>
            <button v-if="!app.isLocal" id="logout-button" @click="logout">
              <Icon name="logout" />Log out
            </button>
          </div>
        </div>
      </div>
    </div>
  </header>
</template>

<style>
#header {
  display: flex;
  flex-direction: row;
  align-items: center;
  gap: 24px;
  margin: 0;
  height: 52px;
  min-height: 52px;
  padding: 0 12px 0 20px;
  position: relative;
  z-index: 30;
  background-color: var(--header-bg);
  color: var(--header-text);
}

#page-title {
  margin: 0;
  font-size: 18px;
  font-weight: 700;
  letter-spacing: -0.01em;
}

#page-title a {
  display: flex;
  align-items: center;
  gap: 10px;
}

.brand-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: #e0523f;
}

#nav {
  display: flex;
  flex-direction: row;
  gap: 4px;
  flex: 1;
}

#nav .menu-button {
  padding: 7px 14px;
  border-radius: var(--radius);
  color: var(--header-muted);
  font-weight: 500;
  transition: background-color 0.12s, color 0.12s;
}

#nav .menu-button:hover {
  background: rgba(255, 255, 255, 0.08);
  color: var(--header-text);
}

#nav .menu-button.active {
  background: rgba(255, 255, 255, 0.14);
  color: var(--header-text);
  font-weight: 600;
}

#nav .menu-button.disabled {
  opacity: 0.5;
  cursor: default;
}

#nav .menu-button.disabled:hover {
  background: transparent;
  color: var(--header-muted);
}

.header-right {
  display: flex;
  align-items: center;
  gap: 8px;
  justify-content: flex-end;
}

.library-select {
  height: 34px;
  background: transparent;
  color: var(--header-text);
  border: 1px solid rgba(255, 255, 255, 0.2);
  border-radius: var(--radius);
  padding: 0 8px;
  max-width: 200px;
  cursor: pointer;
}

.library-select option {
  color: #17202b;
  background: #ffffff;
}

#profile {
  position: relative;
  display: flex;
}

#profile-icon {
  width: 40px;
  height: 40px;
  padding: 0;
  font-size: 26px;
  color: var(--header-text);
  background: none;
  border: none;
  border-radius: 50%;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
}

.avatar {
  width: 32px;
  height: 32px;
  border-radius: 50%;
  background: #3a4a61;
  color: #ffffff;
  font-size: 13px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
}

#profile-icon:hover .avatar {
  background: #4a5d78;
}

/* Hover gap bridge: the menu sits a little below the button but stays open on the way down. */
#profile-menu {
  visibility: hidden;
  opacity: 0;
  transition: opacity 0.12s, visibility 0.12s;
  position: absolute;
  top: 100%;
  right: 0;
  padding-top: 6px;
}

#profile.open #profile-menu {
  visibility: visible;
  opacity: 1;
}

#profile-menu-options {
  position: static;
  min-width: 200px;
}

.profile-name {
  color: var(--text-2);
  padding: 6px 10px 8px;
  font-size: 12px;
  border-bottom: 1px solid var(--border);
  margin-bottom: 4px;
}

#profile-menu-options #logout-button {
  color: var(--danger-text);
}

#profile-menu-options #logout-button .icon {
  color: inherit;
}

.mobile-only {
  display: none !important;
}

@media (max-width: 900px) {
  #header {
    padding: 0 6px 0 16px;
    gap: 12px;
  }
  #nav {
    display: none;
  }
  #page-title {
    flex: 1;
    font-size: 17px;
  }
  .library-select {
    max-width: 150px;
  }
  .mobile-only {
    display: flex !important;
  }
}
</style>
