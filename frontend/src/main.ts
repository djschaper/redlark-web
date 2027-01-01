import { createPinia } from 'pinia'
import { createApp } from 'vue'
import { createRouter, createWebHistory } from 'vue-router'
import App from './App.vue'
import { installErrorReporting } from './lib/errorReport'
import { listenForInstall } from './lib/install'
import { installStaleBuildRecovery } from './lib/staleBuild'
import '@fontsource-variable/inter'
import './styles/main.css'
import HomeView from './views/HomeView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'home', component: HomeView },
    { path: '/sets', name: 'sets', component: HomeView, props: { openSets: true } },
    { path: '/login', name: 'login', component: () => import('./views/LoginView.vue') },
    // Opened from links Redlark emails: confirm a new account, or choose a new password.
    { path: '/verify-email', name: 'verify-email', component: () => import('./views/LoginView.vue') },
    { path: '/reset-password', name: 'reset-password', component: () => import('./views/LoginView.vue') },
    { path: '/confirm-email', name: 'confirm-email', component: () => import('./views/LoginView.vue') },
    // Open without signing in.
    { path: '/privacy', name: 'privacy', component: () => import('./views/LegalView.vue'), props: { doc: 'privacy' }, meta: { public: true } },
    { path: '/terms', name: 'terms', component: () => import('./views/LegalView.vue'), props: { doc: 'terms' }, meta: { public: true } },
    { path: '/account', name: 'account', component: () => import('./views/AccountView.vue') },
    { path: '/settings', name: 'settings', component: () => import('./views/SettingsView.vue') },
    { path: '/library', name: 'library', component: () => import('./views/LibraryView.vue') },
    { path: '/libraries', name: 'libraries', component: () => import('./views/LibrariesView.vue') },
    { path: '/org', name: 'org', component: () => import('./views/OrgView.vue') },
    { path: '/organizations', name: 'organizations', component: () => import('./views/OrganizationsView.vue') },
    { path: '/admin', name: 'admin', component: () => import('./views/AdminView.vue') },
    { path: '/reports', name: 'reports', component: () => import('./views/ReportsView.vue') },
    { path: '/whats-new', name: 'whats-new', component: () => import('./views/WhatsNewView.vue') },
    { path: '/feedback', name: 'feedback', component: () => import('./views/FeedbackView.vue') },
    { path: '/songs/new', name: 'new-song', component: () => import('./views/SongEditView.vue') },
    { path: '/songs/:id/edit', name: 'edit-song', component: () => import('./views/SongEditView.vue'), props: true },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

// Before anything else, so the browser's offer to install isn't missed.
listenForInstall()

const app = createApp(App)
const reportError = installErrorReporting(app)
// A tab left open across an update reloads itself when it can't find the old build's files.
installStaleBuildRecovery(router, reportError)
app.use(createPinia()).use(router).mount('#app')
