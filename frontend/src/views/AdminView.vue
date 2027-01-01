<script setup lang="ts">
// Site admins only: every account and organization on this Redlark server. The server checks
// is_admin on each request; this page just hides itself from everyone else.
import { computed, ref, watch } from 'vue'
import Icon from '../components/Icon.vue'
import { api } from '../lib/api'
import type { AdminOrg, AdminUser, BlockedEmail, OrgRole } from '../lib/types'
import { useAppStore } from '../stores/app'

const app = useAppStore()
const users = ref<AdminUser[]>([])
const orgs = ref<AdminOrg[]>([])
const blocked = ref<BlockedEmail[]>([])
const loaded = ref(false)
const query = ref('')
const isAdmin = computed(() => !!app.user?.is_admin)

async function load() {
  if (!isAdmin.value) return
  try {
    ;[users.value, orgs.value, blocked.value] = await Promise.all([
      api.adminUsers(),
      api.adminOrgs(),
      api.adminBlockedEmails(),
    ])
    loaded.value = true
  } catch (e) {
    app.fail(e)
  }
}
watch(isAdmin, load, { immediate: true })

const shownUsers = computed(() => {
  const q = query.value.trim().toLowerCase()
  if (!q) return users.value
  return users.value.filter(
    (u) =>
      u.email.includes(q) || u.name.toLowerCase().includes(q) || u.orgs.some((o) => o.name.toLowerCase().includes(q)),
  )
})

async function run(action: () => Promise<unknown>, done?: string) {
  try {
    await action()
    await load()
    if (done) app.notify(done)
    return true
  } catch (e) {
    app.fail(e)
    return false
  }
}

function day(iso: string | null): string {
  if (!iso) return 'Never'
  return new Date(iso).toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' })
}

function size(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} MB`
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`
}

const ROLE_NAMES: Record<OrgRole, string> = { member: 'Member', admin: 'Admin', owner: 'Owner' }

// Addresses SES reported as bouncing for good or as complaining: Redlark doesn't email them.
const BLOCK_REASONS: Record<BlockedEmail['reason'], string> = {
  bounce: 'Bounced',
  complaint: 'Marked as spam',
}

function allowEmail(b: BlockedEmail) {
  if (!confirm(`Email ${b.email} again? If it still bounces or complains, SES reports it again.`)) return
  run(() => api.adminAllowEmail(b.email), `Redlark will email ${b.email} again`)
}

// ---------------------------------------------------------------- new account
const blank = () => ({
  email: '',
  name: '',
  password: '',
  kind: 'own' as 'own' | 'join',
  orgName: '',
  libraryName: '',
  orgId: '',
  role: 'member' as OrgRole,
  siteAdmin: false,
})
const form = ref(blank())
const formOpen = ref(false)
const canCreate = computed(() => {
  const f = form.value
  return f.email.includes('@') && f.password.length >= 8 && (f.kind === 'own' ? !!f.orgName.trim() : !!f.orgId)
})

async function createAccount() {
  const f = form.value
  const data =
    f.kind === 'own'
      ? { org_name: f.orgName.trim(), library_name: f.libraryName.trim() || f.orgName.trim() }
      : { org_id: f.orgId, role: f.role }
  const ok = await run(
    () => api.adminCreateUser({ email: f.email, name: f.name, password: f.password, is_admin: f.siteAdmin, ...data }),
    `Made an account for ${f.email.trim().toLowerCase()}. Pass on the starting password yourself.`,
  )
  if (ok) {
    form.value = blank()
    formOpen.value = false
  }
}

// ---------------------------------------------------------------- one account's actions
const joining = ref<{ userId: string; orgId: string; role: OrgRole } | null>(null)

function startJoin(u: AdminUser) {
  const other = orgs.value.find((o) => !u.orgs.some((x) => x.id === o.id))
  joining.value = { userId: u.id, orgId: other?.id || '', role: 'member' }
}

async function saveJoin() {
  const j = joining.value
  if (!j?.orgId) return
  if (await run(() => api.adminAddToOrg(j.orgId, { user_id: j.userId, role: j.role }), 'Added to the organization'))
    joining.value = null
}

function resetPassword(u: AdminUser) {
  const password = prompt(`New password for ${u.email} (at least 8 characters). They'll be signed out everywhere.`)
  if (password == null) return
  run(() => api.adminSetPassword(u.id, password), `Password changed for ${u.email}. Pass it on yourself.`)
}

function toggleDisabled(u: AdminUser) {
  if (!u.disabled && !confirm(`Turn off ${u.email}? They're signed out and can't sign in until you turn it back on.`))
    return
  run(
    () => api.adminUpdateUser(u.id, { disabled: !u.disabled }),
    u.disabled ? `${u.email} can sign in again` : `${u.email} is turned off`,
  )
}

function toggleSiteAdmin(u: AdminUser) {
  const ask = u.is_admin
    ? `Remove site admin from ${u.email}?`
    : `Make ${u.email} a site admin? They'll see every library and this page.`
  if (!confirm(ask)) return
  run(() => api.adminUpdateUser(u.id, { is_admin: !u.is_admin }))
}

async function deleteAccount(u: AdminUser) {
  try {
    const plan = await api.adminDeletePlan(u.id)
    if (plan.blocked_by.length) {
      const names = plan.blocked_by.map((o) => o.name).join(', ')
      app.notify(`${u.email} is the only owner of ${names}. Make someone else an owner there first.`, true)
      return
    }
    const lines = [`Delete ${u.email} for good? This can't be undone.`]
    if (plan.delete_orgs.length)
      lines.push(
        `\nThese organizations go too, with every library, song, set and file in them, because no one else is in them: ${plan.delete_orgs.map((o) => o.name).join(', ')}.`,
      )
    if (plan.leave_orgs.length)
      lines.push(
        `\nThey leave ${plan.leave_orgs.map((o) => o.name).join(', ')}. Their name stays on past sets there.`,
      )
    if (!confirm(lines.join('\n'))) return
  } catch (e) {
    app.fail(e)
    return
  }
  run(() => api.adminDeleteUser(u.id), `Deleted ${u.email}`)
}
</script>

<template>
  <div class="form-page admin-page">
    <div class="panel">
      <h2><Icon name="userShield" /> Admin</h2>
      <p v-if="app.isLocal" class="muted">The admin page is part of the online Redlark.</p>
      <p v-else-if="!isAdmin" class="muted">Only site admins can open this page.</p>
      <template v-else>
        <p class="muted admin-intro">
          Everyone on this Redlark server. Redlark doesn't email starting or reset passwords set here, so pass them on yourself.
        </p>

        <h3>New account</h3>
        <div v-if="!formOpen" class="row">
          <button id="admin-new-account" class="btn" @click="formOpen = true"><Icon name="plus" /> New account</button>
        </div>
        <div v-else class="admin-form">
          <div class="admin-grid">
            <div class="field">
              <label for="admin-email">Email</label>
              <input id="admin-email" v-model="form.email" class="text-input" type="email" autocomplete="off" />
            </div>
            <div class="field">
              <label for="admin-name">Name</label>
              <input id="admin-name" v-model="form.name" class="text-input" autocomplete="off" />
            </div>
            <div class="field">
              <label for="admin-password">Starting password</label>
              <input
                id="admin-password"
                v-model="form.password"
                class="text-input"
                type="text"
                autocomplete="new-password"
                placeholder="At least 8 characters"
              />
            </div>
          </div>
          <div class="row admin-kind" role="radiogroup" aria-label="Organization">
            <label><input v-model="form.kind" type="radio" value="own" /> Their own new organization</label>
            <label><input v-model="form.kind" type="radio" value="join" :disabled="!orgs.length" /> Join one</label>
          </div>
          <div v-if="form.kind === 'own'" class="admin-grid">
            <div class="field">
              <label for="admin-org-name">Organization name</label>
              <input id="admin-org-name" v-model="form.orgName" class="text-input" placeholder="Like Hope Church" />
            </div>
            <div class="field">
              <label for="admin-library-name">First library</label>
              <input
                id="admin-library-name"
                v-model="form.libraryName"
                class="text-input"
                :placeholder="form.orgName || 'Same as the organization'"
              />
            </div>
          </div>
          <div v-else class="admin-grid">
            <div class="field">
              <label for="admin-join-org">Organization</label>
              <select id="admin-join-org" v-model="form.orgId" class="text-input">
                <option value="" disabled>Pick one</option>
                <option v-for="o in orgs" :key="o.id" :value="o.id">{{ o.name }}</option>
              </select>
            </div>
            <div class="field">
              <label for="admin-join-role">Role</label>
              <select id="admin-join-role" v-model="form.role" class="text-input">
                <option v-for="(label, r) in ROLE_NAMES" :key="r" :value="r">{{ label }}</option>
              </select>
            </div>
          </div>
          <label class="admin-check"><input v-model="form.siteAdmin" type="checkbox" /> Site admin (sees every library and this page)</label>
          <div class="row">
            <button class="btn" :disabled="!canCreate" @click="createAccount">Create account</button>
            <button class="btn secondary" @click="formOpen = false">Cancel</button>
          </div>
        </div>

        <h3>
          Accounts <span class="count">{{ users.length }}</span>
        </h3>
        <input
          v-if="users.length > 5"
          v-model="query"
          class="text-input admin-search"
          type="search"
          placeholder="Search by name, email or organization"
          aria-label="Search accounts"
        />
        <ul class="admin-list admin-users">
          <li v-for="u in shownUsers" :key="u.id" :class="{ off: u.disabled }">
            <div class="admin-user">
              <div class="admin-user-head">
                <strong>{{ u.name || u.email }}</strong>
                <span v-if="u.is_admin" class="chip">Site admin</span>
                <span v-if="u.disabled" class="chip warn">Turned off</span>
                <span v-if="u.id === app.user?.id" class="chip">You</span>
              </div>
              <span class="admin-sub">{{ u.email }}</span>
              <span class="admin-sub">
                {{ u.orgs.map((o) => `${o.name} (${ROLE_NAMES[o.role]})`).join(', ') || 'No organization' }}
              </span>
              <span class="admin-meta">
                Signed up {{ day(u.created_at) }} · Last sign-in {{ day(u.last_sign_in) }} · {{ u.libraries }}
                {{ u.libraries === 1 ? 'library' : 'libraries' }}
              </span>
              <div v-if="joining?.userId === u.id" class="row admin-join">
                <select v-model="joining.orgId" class="text-input" aria-label="Organization">
                  <option value="" disabled>Pick an organization</option>
                  <option v-for="o in orgs" :key="o.id" :value="o.id">{{ o.name }}</option>
                </select>
                <select v-model="joining.role" class="text-input" aria-label="Role">
                  <option v-for="(label, r) in ROLE_NAMES" :key="r" :value="r">{{ label }}</option>
                </select>
                <button class="btn small" :disabled="!joining.orgId" @click="saveJoin">Add</button>
                <button class="btn secondary small" @click="joining = null">Cancel</button>
              </div>
              <div v-else class="row admin-actions">
                <!-- Not for yourself: you reach a church's songs only when someone there adds you. -->
                <button v-if="u.id !== app.user?.id" class="btn secondary small" @click="startJoin(u)">
                  Add to organization or change role
                </button>
                <button class="btn secondary small" @click="resetPassword(u)">Set password</button>
                <template v-if="u.id !== app.user?.id">
                  <button class="btn secondary small" @click="toggleSiteAdmin(u)">
                    {{ u.is_admin ? 'Remove site admin' : 'Make site admin' }}
                  </button>
                  <button class="btn secondary small" @click="toggleDisabled(u)">
                    {{ u.disabled ? 'Turn on' : 'Turn off' }}
                  </button>
                  <button class="btn danger small" @click="deleteAccount(u)"><Icon name="trash" /> Delete</button>
                </template>
              </div>
            </div>
          </li>
          <li v-if="loaded && !shownUsers.length" class="muted">No accounts match.</li>
        </ul>

        <h3>
          Organizations <span class="count">{{ orgs.length }}</span>
        </h3>
        <ul class="admin-list admin-orgs">
          <li v-for="o in orgs" :key="o.id">
            <div class="admin-user">
              <div class="admin-user-head"><strong>{{ o.name }}</strong></div>
              <span class="admin-sub">
                {{ o.members.map((m) => `${m.name || m.email} (${ROLE_NAMES[m.role]})`).join(', ') || 'No members' }}
              </span>
              <span class="admin-sub">
                Libraries: {{ o.libraries.map((l) => l.name).join(', ') || 'none' }}
              </span>
              <span class="admin-meta">
                Made {{ day(o.created_at) }} · {{ o.songs }} songs · {{ o.sets }} sets · {{ size(o.storage_bytes) }} of files
              </span>
            </div>
          </li>
          <li v-if="loaded && !orgs.length" class="muted">No organizations yet.</li>
        </ul>

        <h3>
          Blocked email addresses <span class="count">{{ blocked.length }}</span>
        </h3>
        <p class="muted admin-intro">
          Amazon SES reported that email to these bounced for good or was marked as spam, so Redlark doesn't
          send to them. People asking for an email there are told why it doesn't come.
        </p>
        <ul class="admin-list admin-blocked">
          <li v-for="b in blocked" :key="b.email">
            <div class="admin-user">
              <div class="admin-user-head"><strong>{{ b.email }}</strong></div>
              <span class="admin-meta">
                {{ BLOCK_REASONS[b.reason] ?? b.reason }} · {{ day(b.created_at) }}<template v-if="b.detail"> · {{ b.detail }}</template>
              </span>
            </div>
            <button class="btn secondary small" @click="allowEmail(b)">Allow again</button>
          </li>
          <li v-if="loaded && !blocked.length" class="muted">None. Every address is emailed as usual.</li>
        </ul>
      </template>
    </div>
  </div>
</template>

<style>
.admin-intro {
  margin: 0 0 8px;
}

.admin-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
}

.admin-form .field {
  margin-bottom: 0;
}

.admin-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
  gap: 12px;
}

.admin-kind,
.admin-check {
  display: flex;
  gap: 16px;
  align-items: center;
}

.admin-check {
  gap: 6px;
}

.admin-search {
  margin-bottom: 6px;
  width: 100%;
  box-sizing: border-box;
}

.admin-list {
  list-style: none;
  margin: 0;
  padding: 0;
}

.admin-list li {
  display: flex;
  padding: 12px 0;
  border-bottom: 1px solid var(--border);
}

.admin-list li:last-child {
  border-bottom: 0;
}

.admin-sub {
  color: var(--text-2);
  font-size: 13px;
  overflow-wrap: anywhere;
}

.admin-user {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
}

.admin-user-head {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.admin-users li.off .admin-user-head strong {
  color: var(--text-2);
}

.admin-meta {
  color: var(--text-2);
  font-size: 12px;
}

.admin-blocked li {
  align-items: center;
  gap: 10px;
}

.admin-actions,
.admin-join {
  margin-top: 6px;
}

</style>
