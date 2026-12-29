<script setup lang="ts">
// Menu > Account (hosted app): your name, your sign-in email (and changing it, confirmed by a link
// sent to the new address), changing your password, signing out other devices, and deleting your account.
import { computed, onMounted, ref } from 'vue'
import { api, type PendingEmailChange } from '../lib/api'
import DeleteAccount from '../components/DeleteAccount.vue'
import { useAppStore } from '../stores/app'

const app = useAppStore()

const myName = ref(app.user?.name ?? '')
const savingName = ref(false)
async function saveName() {
  savingName.value = true
  try {
    const { user } = await api.updateMe({ name: myName.value })
    if (app.info && user) app.info.user = user
    myName.value = user?.name ?? myName.value
    app.notify('Name saved')
  } catch (e) {
    app.fail(e)
  } finally {
    savingName.value = false
  }
}

// Changing your sign-in email: a link goes to the new address, and the change happens when it's opened.
const emailOn = computed(() => !!app.info?.email_enabled)
const pending = ref<PendingEmailChange | null>(null)
const changingEmail = ref(false)
const newEmail = ref('')
const emailPassword = ref('')
const emailError = ref('')
const sendingEmail = ref(false)
const canSendEmail = computed(
  () =>
    !sendingEmail.value &&
    !!emailPassword.value &&
    /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(newEmail.value.trim()) &&
    newEmail.value.trim().toLowerCase() !== app.user?.email,
)
const pendingExpires = computed(() =>
  pending.value
    ? new Date(pending.value.expires_at).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
    : '',
)

async function loadEmailChange() {
  try {
    pending.value = (await api.emailChange()).pending
  } catch {
    pending.value = null
  }
}

function openEmailChange() {
  changingEmail.value = true
  newEmail.value = emailPassword.value = emailError.value = ''
}

function closeEmailChange() {
  changingEmail.value = false
  newEmail.value = emailPassword.value = emailError.value = ''
}

async function requestEmailChange() {
  emailError.value = ''
  sendingEmail.value = true
  try {
    pending.value = (await api.requestEmailChange(emailPassword.value, newEmail.value.trim())).pending
    closeEmailChange()
    app.notify(`Confirmation link sent to ${pending.value?.email}`)
  } catch (e) {
    emailError.value = e instanceof Error ? e.message : String(e)
  } finally {
    sendingEmail.value = false
  }
}

async function cancelEmailChange() {
  try {
    await api.cancelEmailChange()
    pending.value = null
    app.notify('Email change cancelled')
  } catch (e) {
    app.fail(e)
  }
}

const currentPassword = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const passwordError = ref('')
const changingPassword = ref(false)
const mismatch = computed(() => !!confirmPassword.value && newPassword.value !== confirmPassword.value)
const canChange = computed(
  () => !changingPassword.value && !!currentPassword.value && newPassword.value.length >= 8 && newPassword.value === confirmPassword.value,
)

async function changePassword() {
  passwordError.value = ''
  changingPassword.value = true
  try {
    const { signed_out } = await api.changePassword(currentPassword.value, newPassword.value)
    currentPassword.value = newPassword.value = confirmPassword.value = ''
    otherDevices.value = 0
    pending.value = null // a new password cancels a waiting email change
    app.notify(signed_out ? `Password changed. ${devices(signed_out)} signed out.` : 'Password changed')
  } catch (e) {
    passwordError.value = e instanceof Error ? e.message : String(e)
  } finally {
    changingPassword.value = false
  }
}

// Other browsers, phones and desktop app connections signed in to this account.
const otherDevices = ref<number | null>(null)
const signingOut = ref(false)
const devices = (n: number) => (n === 1 ? '1 other device' : `${n} other devices`)

async function loadSessions() {
  try {
    otherDevices.value = (await api.mySessions()).others
  } catch {
    otherDevices.value = null
  }
}

async function signOutOthers() {
  if (!confirm('Sign out of Redlark on every other device? This one stays signed in.')) return
  signingOut.value = true
  try {
    const { signed_out } = await api.signOutOthers()
    otherDevices.value = 0
    app.notify(signed_out ? `${devices(signed_out)} signed out` : 'No other devices were signed in')
  } catch (e) {
    app.fail(e)
  } finally {
    signingOut.value = false
  }
}

onMounted(() => {
  if (!app.isLocal && app.user) {
    loadSessions()
    loadEmailChange()
  }
})
</script>

<template>
  <div class="form-page account-page">
    <div class="panel">
      <h2>Account</h2>
      <p v-if="app.isLocal" class="muted">
        Accounts are part of the online app. Your settings are on the <RouterLink to="/settings">Settings</RouterLink> page.
      </p>
      <template v-else-if="app.user">
        <h3>Your details</h3>
        <form class="field" @submit.prevent="saveName">
          <label class="label" for="my-name">Name</label>
          <div class="row">
            <input id="my-name" v-model="myName" class="text-input" type="text" maxlength="255" autocomplete="name" required />
            <button class="btn" type="submit" :disabled="savingName || !myName.trim() || myName.trim() === app.user.name">Save name</button>
          </div>
          <small class="muted">Shown to other people on teams, in set rosters and in libraries.</small>
        </form>
        <div class="field">
          <span class="label">Email</span>
          <div id="my-email" class="account-email">{{ app.user.email }}</div>
          <small class="muted">You sign in with this email, and Redlark's emails go to it.</small>
          <div v-if="pending" id="email-pending" class="email-pending">
            <p>
              We sent a link to <strong>{{ pending.email }}</strong>. Open it to sign in with that address instead. Until then, you
              still sign in with {{ app.user.email }}. The link expires {{ pendingExpires }}.
            </p>
            <div class="row">
              <button type="button" class="btn secondary" @click="cancelEmailChange">Cancel change</button>
            </div>
          </div>
          <div v-if="!changingEmail" class="row">
            <button id="change-email" type="button" class="btn secondary" :disabled="!emailOn" @click="openEmailChange">
              {{ pending ? 'Use a different email' : 'Change email' }}
            </button>
          </div>
          <small v-if="!emailOn" class="muted">Changing your email needs email sending set up on this server. Ask your Redlark admin.</small>
        </div>
        <form v-if="changingEmail" class="account-email-change" @submit.prevent="requestEmailChange">
          <div class="field">
            <label class="label" for="new-email">New email</label>
            <input id="new-email" v-model="newEmail" class="text-input" type="email" maxlength="255" autocomplete="email" required />
          </div>
          <div class="field">
            <label class="label" for="email-password">Current password</label>
            <input id="email-password" v-model="emailPassword" class="text-input" type="password" autocomplete="current-password" required />
          </div>
          <p v-if="emailError" class="error-text">{{ emailError }}</p>
          <div class="row">
            <button class="btn" type="submit" :disabled="!canSendEmail">{{ sendingEmail ? 'Sending…' : 'Send confirmation link' }}</button>
            <button class="btn secondary" type="button" @click="closeEmailChange">Cancel</button>
          </div>
          <small class="muted">We'll email a link to the new address and let your current one know. Your email changes once you open the link.</small>
        </form>

        <h3>Password</h3>
        <form class="account-password" @submit.prevent="changePassword">
          <!-- Lets password managers save the new password against this account. -->
          <input type="email" class="visually-hidden" :value="app.user.email" autocomplete="username" readonly tabindex="-1" aria-hidden="true" />
          <div class="field">
            <label class="label" for="current-password">Current password</label>
            <input id="current-password" v-model="currentPassword" class="text-input" type="password" autocomplete="current-password" required />
          </div>
          <div class="field">
            <label class="label" for="new-password">New password</label>
            <input id="new-password" v-model="newPassword" class="text-input" type="password" autocomplete="new-password" minlength="8" required />
            <small class="muted">At least 8 characters.</small>
          </div>
          <div class="field">
            <label class="label" for="confirm-password">Confirm new password</label>
            <input id="confirm-password" v-model="confirmPassword" class="text-input" type="password" autocomplete="new-password" required />
            <small v-if="mismatch" class="error-text">The new passwords don't match.</small>
          </div>
          <p v-if="passwordError" class="error-text">{{ passwordError }}</p>
          <div class="row">
            <button class="btn" type="submit" :disabled="!canChange">{{ changingPassword ? 'Changing…' : 'Change password' }}</button>
          </div>
          <small class="muted">This signs you out on your other devices. You stay signed in here.</small>
        </form>

        <h3>Devices</h3>
        <div class="field">
          <span id="device-count">
            <template v-if="otherDevices === null">Signed in on this device.</template>
            <template v-else-if="otherDevices === 0">Signed in on this device only.</template>
            <template v-else>Signed in on this device and {{ devices(otherDevices) }}.</template>
          </span>
          <div class="row">
            <button type="button" class="btn secondary" :disabled="signingOut || otherDevices === 0" @click="signOutOthers">
              Sign out other devices
            </button>
          </div>
          <small class="muted">Other browsers, phones and the desktop app's online connection will need to sign in again.</small>
        </div>

        <h3>Delete my account</h3>
        <DeleteAccount />
      </template>
    </div>
  </div>
</template>

<style>
.account-page #my-name {
  flex: 1;
  max-width: 320px;
}

.account-page .text-input[type='password'],
.account-page #new-email {
  max-width: 320px;
}

.email-pending {
  margin-top: 8px;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface-2);
}

.email-pending p {
  margin: 0 0 8px;
  overflow-wrap: anywhere;
}

.account-email-change {
  margin-bottom: 4px;
}

.account-email-change > .row {
  margin-bottom: 8px;
}

.account-email {
  font-weight: 500;
  overflow-wrap: anywhere;
}

.account-password {
  margin-bottom: 4px;
}

.account-password > .row {
  margin-bottom: 8px;
}

.visually-hidden {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
  border: 0;
  padding: 0;
}
</style>
