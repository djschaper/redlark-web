<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, ApiError } from '../lib/api'
import { useAppStore } from '../stores/app'

const app = useAppStore()
const router = useRouter()
const route = useRoute()

// login / signup / forgot: forms. sent: "check your email". reset, verify and email: opened from an
// emailed link (email: the link sent to a new sign-in email from the Account page).
type Mode = 'login' | 'signup' | 'forgot' | 'sent' | 'reset' | 'verify' | 'email'
// An invite (someone added you to a library) opens the same page to choose a first password.
const invited = computed(() => route.query.invite === '1')
const LINK_MODES: Record<string, Mode> = { 'reset-password': 'reset', 'verify-email': 'verify', 'confirm-email': 'email' }
const mode = ref<Mode>(LINK_MODES[String(route.name)] ?? (route.query.forgot ? 'forgot' : 'login'))
const email = ref('')
const password = ref('')
const name = ref('')
const libraryName = ref('')
const error = ref('')
const notice = ref('')
const busy = ref(false)
// What the "check your email" screen is about, and whether it can send a confirmation again.
const sentFor = ref<'verify' | 'reset'>('verify')
const unconfirmed = ref(false)

const emailOn = computed(() => !!app.info?.email_enabled)
const token = computed(() => (typeof route.query.token === 'string' ? route.query.token : ''))

async function signedIn(user: NonNullable<typeof app.info>['user']) {
  if (app.info) app.info.user = user
  await app.loadLibraries()
  router.replace((route.query.next as string) || '/')
}

async function run(fn: () => Promise<void>) {
  error.value = ''
  notice.value = ''
  busy.value = true
  try {
    await fn()
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e)
  } finally {
    busy.value = false
  }
}

function submit() {
  run(async () => {
    unconfirmed.value = false
    if (mode.value === 'signup') {
      const res = await api.signup({ email: email.value, password: password.value, name: name.value, library_name: libraryName.value })
      if (res.verify) {
        sentFor.value = 'verify'
        mode.value = 'sent'
        return
      }
      await signedIn(res.user ?? null)
    } else if (mode.value === 'forgot') {
      await api.forgotPassword(email.value)
      sentFor.value = 'reset'
      mode.value = 'sent'
    } else if (mode.value === 'reset') {
      const res = await api.resetPassword(token.value, password.value)
      await signedIn(res.user)
    } else {
      try {
        const res = await api.login(email.value, password.value)
        await signedIn(res.user)
      } catch (e) {
        // 403: right password, but the account's email isn't confirmed yet.
        if (e instanceof ApiError && e.status === 403 && emailOn.value && /confirm your email/i.test(e.message)) unconfirmed.value = true
        throw e
      }
    }
  })
}

function resend() {
  run(async () => {
    await api.resendVerification(email.value)
    unconfirmed.value = false
    notice.value = `We sent a new link to ${email.value}.`
  })
}

function show(next: Mode) {
  mode.value = next
  error.value = ''
  notice.value = ''
  unconfirmed.value = false
  if (route.name !== 'login') router.replace({ name: 'login' })
}

onMounted(() => {
  if (mode.value === 'verify')
    run(async () => {
      const res = await api.verifyEmail(token.value)
      await signedIn(res.user)
    })
  else if (mode.value === 'email')
    run(async () => {
      const res = await api.confirmEmailChange(token.value)
      if (app.info) app.info.user = res.user
      await app.loadLibraries()
      router.replace({ name: 'account' })
      app.notify(`You now sign in with ${res.user?.email}`)
    })
})
</script>

<template>
  <div class="login-page">
    <div v-if="mode === 'sent'" class="login-card">
      <h1><span class="brand-dot" aria-hidden="true"></span>Check your email</h1>
      <p v-if="sentFor === 'verify'" class="login-text">
        We sent a link to <strong>{{ email }}</strong>. Open it to confirm your email address and start using Redlark.
      </p>
      <p v-else class="login-text">
        If <strong>{{ email }}</strong> has a Redlark account, we sent it a link to choose a new password. The link expires in 1 hour.
      </p>
      <p v-if="notice" class="login-notice">{{ notice }}</p>
      <p v-if="error" class="error-text">{{ error }}</p>
      <button v-if="sentFor === 'verify'" type="button" class="btn secondary" :disabled="busy" @click="resend">Send the email again</button>
      <button type="button" class="link" @click="show('login')">Back to log in</button>
    </div>

    <div v-else-if="mode === 'verify'" class="login-card">
      <h1><span class="brand-dot" aria-hidden="true"></span>Redlark</h1>
      <p v-if="busy || !error" class="login-text">Confirming your email address…</p>
      <p v-if="error" class="error-text">{{ error }}</p>
      <button v-if="error" type="button" class="btn" @click="show('login')">Go to log in</button>
    </div>

    <div v-else-if="mode === 'email'" class="login-card">
      <h1><span class="brand-dot" aria-hidden="true"></span>Redlark</h1>
      <p v-if="busy || !error" class="login-text">Confirming your new email address…</p>
      <p v-if="error" class="error-text">{{ error }}</p>
      <RouterLink v-if="error && app.user" class="btn" :to="{ name: 'account' }">Back to Account</RouterLink>
      <button v-else-if="error" type="button" class="btn" @click="show('login')">Go to log in</button>
    </div>

    <form v-else class="login-card" @submit.prevent="submit">
      <h1><span class="brand-dot" aria-hidden="true"></span>Redlark</h1>
      <p v-if="mode === 'forgot'" class="login-text">Enter your account's email and we'll send you a link to choose a new password.</p>
      <p v-if="mode === 'reset' && invited" class="login-text">
        Choose a password for your Redlark account. You'll use it with this email address to sign in.
      </p>
      <p v-else-if="mode === 'reset'" class="login-text">Choose a new password. You'll be signed out on your other devices.</p>
      <input
        v-if="mode !== 'reset'"
        v-model="email"
        class="text-input"
        type="email"
        placeholder="Email"
        aria-label="Email"
        autocomplete="username"
        required
      />
      <input
        v-if="mode !== 'forgot'"
        v-model="password"
        class="text-input"
        type="password"
        :placeholder="mode === 'reset' ? 'New password' : 'Password'"
        :aria-label="mode === 'reset' ? 'New password' : 'Password'"
        :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
        :minlength="mode === 'login' ? undefined : 8"
        required
      />
      <template v-if="mode === 'signup'">
        <input v-model="name" class="text-input" placeholder="Your name" />
        <input v-model="libraryName" class="text-input" placeholder="Library name (e.g. your church)" />
      </template>
      <p v-if="error" class="error-text">{{ error }}</p>
      <p v-if="mode === 'signup'" class="legal-consent">
        By creating an account, you agree to the <RouterLink to="/terms">Terms of use</RouterLink> and the
        <RouterLink to="/privacy">Privacy policy</RouterLink>, including that you're responsible for licensing
        the songs you add.
      </p>
      <p v-if="notice" class="login-notice">{{ notice }}</p>
      <button class="btn" type="submit" :disabled="busy">
        {{ { login: 'Log in', signup: 'Create account', forgot: 'Send reset link', reset: 'Save new password' }[mode] }}
      </button>
      <button v-if="unconfirmed" type="button" class="btn secondary" :disabled="busy" @click="resend">
        Send the confirmation email again
      </button>
      <button v-if="mode === 'login' && emailOn" type="button" class="link" @click="show('forgot')">Forgot password?</button>
      <button v-if="mode === 'forgot' || mode === 'reset'" type="button" class="link" @click="show('login')">Back to log in</button>
      <button v-if="app.info?.allow_signup && (mode === 'login' || mode === 'signup')" type="button" class="link" @click="show(mode === 'signup' ? 'login' : 'signup')">
        {{ mode === 'signup' ? 'I already have an account' : 'Create an account' }}
      </button>
      <p class="login-legal">
        <RouterLink to="/privacy">Privacy policy</RouterLink>
        <span aria-hidden="true">·</span>
        <RouterLink to="/terms">Terms of use</RouterLink>
      </p>
    </form>
  </div>
</template>

<style>
.login-page {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}

.login-card {
  width: 100%;
  max-width: 360px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 28px;
  border-radius: var(--radius-lg);
  background: var(--surface);
  border: 1px solid var(--border);
  box-shadow: var(--shadow-pop);
  box-sizing: border-box;
}

.login-card h1 {
  color: var(--text);
  font-size: 22px;
  font-weight: 700;
  margin: 0 0 12px;
  display: flex;
  align-items: center;
  gap: 10px;
}

.login-card .brand-dot {
  width: 11px;
  height: 11px;
  border-radius: 50%;
  background: #e0523f;
}

.login-card .login-text {
  color: var(--text);
  margin: 0 0 4px;
  line-height: 1.45;
}

.login-card .login-notice {
  color: var(--muted);
  margin: 0;
}

.login-card .btn {
  justify-content: center;
  margin-top: 4px;
}

.login-card .link {
  background: none;
  border: none;
  color: var(--accent-text);
  font-weight: 500;
  padding: 6px;
  cursor: pointer;
}

.login-card .link:hover {
  text-decoration: underline;
}

.legal-consent {
  margin: 2px 0 0;
  font-size: 13px;
  line-height: 1.45;
  color: var(--muted);
}

.login-legal {
  display: flex;
  justify-content: center;
  gap: 8px;
  margin: 6px 0 0;
  font-size: 13px;
  color: var(--muted);
}

.legal-consent a,
.login-legal a {
  color: var(--accent-text);
}
</style>
