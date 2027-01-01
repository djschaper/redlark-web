<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { openFeedback } from '../lib/feedback'
import { installDialogOpen, installed } from '../lib/install'
import { offlineSupported } from '../lib/offline'
import { unseenCount } from '../lib/whatsNew'
import { useAppStore } from '../stores/app'
import Icon from './Icon.vue'
import OrgSwitcher from './OrgSwitcher.vue'

const app = useAppStore()
const router = useRouter()
const route = useRoute()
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

function sendFeedback() {
  menuOpen.value = false
  openFeedback(route.fullPath)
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
      <RouterLink class="menu-button" to="/org" active-class="active">Teams</RouterLink>
      <RouterLink class="menu-button" to="/reports" active-class="active">Reports</RouterLink>
    </nav>

    <div class="header-right">
      <OrgSwitcher />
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
          <span v-if="unseenCount" class="news-dot" aria-hidden="true"></span>
        </button>
        <div id="profile-menu">
          <div id="profile-menu-options" class="menu-popover">
            <button v-if="app.user && !app.isLocal" id="profile-summary" class="profile-name" @click="go('/account')">
              <span class="profile-display-name">{{ app.user.name || app.user.email }}</span>
              <span v-if="app.user.name" class="profile-email">{{ app.user.email }}</span>
            </button>
            <div v-else-if="app.user" class="profile-name">{{ app.user.name || app.user.email }}</div>
            <button v-if="!app.isLocal && app.user" id="account-button" @click="go('/account')"><Icon name="circleUser" />Account</button>
            <button class="mobile-only" @click="go('/org')"><Icon name="users" />Teams</button>
            <button class="mobile-only" @click="go('/reports')"><Icon name="chartSimple" />Reports</button>
            <button v-if="!app.isLocal && app.user" id="organizations-button" @click="go('/organizations')">
              <Icon name="buildingColumns" />Organizations
            </button>
            <button id="libraries-button" @click="go('/libraries')"><Icon name="bookOpen" />Libraries</button>
            <button @click="go('/settings')"><Icon name="gear" />Settings</button>
            <button id="whats-new-button" @click="go('/whats-new')">
              <Icon name="bullhorn" />What's new<span v-if="unseenCount" class="news-dot inline" aria-label="New"></span>
            </button>
            <button v-if="!app.isLocal && app.user" id="feedback-button" @click="sendFeedback">
              <Icon name="comment" />Send feedback
            </button>
            <button v-if="!app.isLocal && app.user?.is_admin" id="feedback-inbox-button" @click="go('/feedback')">
              <Icon name="inbox" />Feedback inbox
            </button>
            <button v-if="app.user?.is_admin" id="admin-button" @click="go('/admin')"><Icon name="userShield" />Admin</button>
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

.header-right {
  display: flex;
  align-items: center;
  gap: 8px;
  justify-content: flex-end;
  margin-left: auto;
  min-width: 0;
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
  position: relative;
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

/* Something in What's new that hasn't been seen on this device. */
.news-dot {
  position: absolute;
  top: 5px;
  right: 5px;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background: #e0523f;
  box-shadow: 0 0 0 2px var(--header-bg);
}

.news-dot.inline {
  position: static;
  margin-left: auto;
  box-shadow: none;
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

/* Name and email at the top of the menu; opens the Account page. */
#profile-menu-options #profile-summary {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 1px;
  width: 100%;
  min-height: 0;
  padding: 6px 10px 8px;
  border-radius: 6px 6px 0 0;
  color: var(--text-2);
  font-size: 12px;
  font-weight: 400;
  text-align: left;
}

.profile-display-name {
  color: var(--text);
  font-size: 14px;
  font-weight: 600;
}

.profile-email {
  max-width: 240px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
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
    flex: none;
    font-size: 17px;
  }
  .mobile-only {
    display: flex !important;
  }
}
</style>
