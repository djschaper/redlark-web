<script setup lang="ts">
// The organization's teams, people (accounts and name-only) and members (hosted app only). It's the
// organization being worked in (picked in the top bar when someone is in more than one); leaving or
// deleting one is on the Organizations page.
import { computed, ref, watch } from 'vue'
import Icon from '../components/Icon.vue'
import { api } from '../lib/api'
import { formatBytes } from '../lib/offline'
import type { OrgMember, OrgRole, Person, Team } from '../lib/types'
import { useAppStore } from '../stores/app'

const app = useAppStore()
const orgId = computed(() => app.orgId)
const org = computed(() => app.org)
const isAdmin = computed(() => org.value?.role === 'admin' || org.value?.role === 'owner')
const isOwner = computed(() => org.value?.role === 'owner')
// Song files (audio and PDFs) across the organization's libraries, against its cap if it has one.
const storage = computed(() => {
  const o = org.value
  if (!o || o.storage_used_bytes === undefined) return null
  const used = o.storage_used_bytes
  const limit = o.storage_limit_bytes ?? null
  const usedText = used ? formatBytes(used) : '0 MB'
  return {
    text: limit ? `${usedText} of ${formatBytes(limit)} used` : `${usedText} used`,
    percent: limit ? Math.min(100, Math.round((used / limit) * 100)) : null,
  }
})

const teams = ref<Team[]>([])
const people = ref<Person[]>([])
const members = ref<OrgMember[]>([])

// Fresh counts (song file space) for the page; the top bar's list may be from a while ago.
async function loadOrgs() {
  if (app.isLocal || app.needsLogin) return
  await app.loadOrgs()
}

async function load() {
  teams.value = []
  people.value = []
  members.value = []
  if (!orgId.value) return
  try {
    ;[teams.value, people.value, members.value] = await Promise.all([
      api.teams(orgId.value),
      api.people(orgId.value),
      api.orgMembers(orgId.value),
    ])
  } catch (e) {
    app.fail(e)
  }
}

watch(() => app.info?.mode, loadOrgs, { immediate: true })
watch(orgId, load, { immediate: true })

async function run(action: () => Promise<unknown>) {
  try {
    await action()
    await load()
  } catch (e) {
    app.fail(e)
  }
}

async function renameOrg() {
  const name = prompt('Organization name', org.value?.name)?.trim()
  if (!name || !org.value) return
  try {
    await api.renameOrg(org.value.id, name)
    org.value.name = name
    await app.loadLibraries()
  } catch (e) {
    app.fail(e)
  }
}

// ---------------------------------------------------------------- teams
const editing = ref<{ id: string | null; name: string; personIds: string[] } | null>(null)

function newTeam() {
  editing.value = { id: null, name: '', personIds: [] }
}

function editTeam(t: Team) {
  editing.value = { id: t.id, name: t.name, personIds: t.people.map((p) => p.id) }
}

function togglePerson(id: string) {
  if (!editing.value) return
  const ids = editing.value.personIds
  editing.value.personIds = ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id]
}

async function saveTeam() {
  const e = editing.value
  if (!e || !e.name.trim()) return
  const data = { name: e.name.trim(), person_ids: e.personIds }
  await run(() => (e.id ? api.updateTeam(orgId.value, e.id, data) : api.createTeam(orgId.value, data)))
  editing.value = null
}

function deleteTeam(t: Team) {
  if (!confirm(`Delete the team ${t.name}? Sets keep the people they already have.`)) return
  run(() => api.deleteTeam(orgId.value, t.id))
}

// ---------------------------------------------------------------- people
const guestName = ref('')

async function addGuest() {
  const name = guestName.value.trim()
  if (!name) return
  await run(() => api.addPerson(orgId.value, name))
  guestName.value = ''
}

function renameGuest(p: Person) {
  const name = prompt('Name', p.name)?.trim()
  if (name && name !== p.name) run(() => api.renamePerson(orgId.value, p.id, name))
}

function deleteGuest(p: Person) {
  if (!confirm(`Remove ${p.name}? They come off every team and set.`)) return
  run(() => api.deletePerson(orgId.value, p.id))
}

// ---------------------------------------------------------------- members (accounts)
const memberEmail = ref('')
const memberRole = ref<OrgRole>('member')
const memberPassword = ref('')
// With email set up, someone new is emailed a link to choose their own password.
const emailOn = computed(() => !!app.info?.email_enabled)

async function addMember() {
  if (!memberEmail.value.trim()) return
  const email = memberEmail.value.trim()
  let invited = false
  await run(async () => {
    const res = await api.addOrgMember(orgId.value, {
      email,
      role: memberRole.value,
      password: emailOn.value ? undefined : memberPassword.value,
    })
    invited = !!res.invited
  })
  memberEmail.value = memberPassword.value = ''
  if (invited) app.notify(`Emailed ${email} a link to choose a password`)
  await app.loadLibraries()
}

function setRole(m: OrgMember, role: string) {
  run(() => api.addOrgMember(orgId.value, { email: m.email, role: role as OrgRole }))
}

function removeMember(m: OrgMember) {
  if (!confirm(`Remove ${m.email} from ${org.value?.name}? They lose access to its libraries.`)) return
  run(() => api.removeOrgMember(orgId.value, m.id))
}

</script>

<template>
  <div class="form-page">
    <div class="panel">
      <p v-if="app.isLocal" class="muted">Teams are part of the online Redlark. Sign in there to plan who plays each set.</p>
      <template v-else-if="org">
        <h2>
          {{ org.name }}
          <button v-if="isAdmin" class="btn secondary small" @click="renameOrg"><Icon name="pen" /> Rename</button>
        </h2>
        <p v-if="storage" class="org-storage muted">
          <span>Song files: {{ storage.text }}</span>
          <span v-if="storage.percent !== null" class="org-storage-bar" role="meter" :aria-valuenow="storage.percent" aria-valuemin="0" aria-valuemax="100" aria-label="Song file space used">
            <span :style="{ width: storage.percent + '%' }" :class="{ full: storage.percent >= 90 }"></span>
          </span>
        </p>

        <h3>Teams</h3>
        <p class="muted">A team is a group that plays together. Pick one on a set, then change who's on it for that week.</p>
        <ul class="org-list">
          <li v-for="t in teams" :key="t.id">
            <div class="org-item-main">
              <strong>{{ t.name }}</strong>
              <span class="org-people">{{ t.people.map((p) => p.name).join(', ') || 'No one yet' }}</span>
            </div>
            <template v-if="isAdmin">
              <button class="btn secondary small" @click="editTeam(t)">Edit</button>
              <button class="btn secondary small" @click="deleteTeam(t)">Delete</button>
            </template>
          </li>
          <li v-if="!teams.length" class="muted">No teams yet.</li>
        </ul>
        <div v-if="editing" class="team-editor">
          <input v-model="editing.name" class="text-input" placeholder="Team name, like Sunday band" />
          <div class="team-people">
            <label v-for="p in people" :key="p.id">
              <input type="checkbox" :checked="editing.personIds.includes(p.id)" @change="togglePerson(p.id)" />
              {{ p.name }}
            </label>
          </div>
          <div class="row">
            <button class="btn" :disabled="!editing.name.trim()" @click="saveTeam">Save team</button>
            <button class="btn secondary" @click="editing = null">Cancel</button>
          </div>
        </div>
        <button v-else-if="isAdmin" class="btn secondary" @click="newTeam"><Icon name="plus" /> New team</button>

        <h3>People</h3>
        <p class="muted">Everyone who can be put on a team. Guests are people without a Redlark login.</p>
        <ul class="org-list">
          <li v-for="p in people" :key="p.id">
            <div class="org-item-main">
              <span>{{ p.name }}</span>
              <span class="org-people">{{ p.user_id ? p.email : 'Guest' }}</span>
            </div>
            <template v-if="isAdmin && !p.user_id">
              <button class="btn secondary small" @click="renameGuest(p)">Rename</button>
              <button class="btn secondary small" @click="deleteGuest(p)">Remove</button>
            </template>
          </li>
        </ul>
        <div v-if="isAdmin" class="row" style="margin-top: 10px">
          <input v-model="guestName" class="text-input" placeholder="Guest's name" @keydown.enter="addGuest" />
          <button class="btn" :disabled="!guestName.trim()" @click="addGuest">Add guest</button>
        </div>

        <h3>Members</h3>
        <p class="muted">People with a login. Admins manage teams and can use every library; members use the libraries they're added to.</p>
        <table class="data people-table">
          <thead>
            <tr><th>Name</th><th>Email</th><th>Role</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="m in members" :key="m.id">
              <td class="person-name">{{ m.name }}</td>
              <td class="person-email">{{ m.email }}</td>
              <td class="person-role">
                <select
                  v-if="isOwner || (isAdmin && m.role !== 'owner')"
                  class="text-input"
                  :value="m.role"
                  @change="setRole(m, ($event.target as HTMLSelectElement).value)"
                >
                  <option value="member">Member</option>
                  <option value="admin">Admin</option>
                  <option v-if="isOwner" value="owner">Owner</option>
                </select>
                <span v-else>{{ m.role }}</span>
              </td>
              <td class="person-remove">
                <button v-if="isOwner || (isAdmin && m.role !== 'owner')" class="btn secondary small" @click="removeMember(m)">
                  Remove
                </button>
              </td>
            </tr>
          </tbody>
        </table>
        <div v-if="isAdmin" class="row people-add" style="margin-top: 10px">
          <input v-model="memberEmail" class="text-input" type="email" placeholder="Email" />
          <select v-model="memberRole" class="text-input">
            <option value="member">Member</option>
            <option value="admin">Admin</option>
            <option v-if="isOwner" value="owner">Owner</option>
          </select>
          <input v-if="!emailOn" v-model="memberPassword" class="text-input" type="text" placeholder="Starting password (new accounts)" />
          <button class="btn" @click="addMember">Add</button>
        </div>
        <p v-if="isAdmin && emailOn" class="muted member-invite-note">
          Someone without a Redlark account gets an email with a link to choose their own password.
          Someone who already has one, in another church say, gets an email saying you added them.
        </p>

        <p class="muted org-manage-link">
          To leave {{ org.name }}, make another organization or delete one, go to
          <RouterLink to="/organizations">Organizations</RouterLink> in the menu.
        </p>
      </template>
      <p v-else class="muted">
        You're not in an organization yet. Make one on the <RouterLink to="/organizations">Organizations</RouterLink>
        page, or ask someone to add you to theirs.
      </p>
    </div>
  </div>
</template>

<style>
.org-manage-link {
  margin-top: 24px;
}

.org-storage {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
  margin: -4px 0 8px;
}

.org-storage-bar {
  flex: 0 1 160px;
  height: 6px;
  border-radius: 3px;
  background: var(--surface-2);
  border: 1px solid var(--border);
  overflow: hidden;
}

.org-storage-bar span {
  display: block;
  height: 100%;
  background: var(--accent);
}

.org-storage-bar span.full {
  background: var(--danger);
}

.org-list {
  list-style: none;
  margin: 0 0 10px;
  padding: 0;
}

.org-list li {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 0;
  border-bottom: 1px solid var(--border);
}

.org-list li:last-child {
  border-bottom: 0;
}

.org-item-main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.org-people {
  color: var(--text-2);
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.team-editor {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  margin-bottom: 10px;
}

.team-people {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
}

.team-people label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
</style>
