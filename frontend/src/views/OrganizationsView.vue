<script setup lang="ts">
// Organizations (from the menu, hosted app): the organizations you're in, with your role. Open one to
// work in it, rename it (admins and owners), go to its teams and members, hand it over to another
// member (owners, for when the person running it changes), leave it, or delete it (owners, with its
// name typed again). New organization makes one with you as its owner.
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import { api } from '../lib/api'
import type { Org, OrgMember } from '../lib/types'
import { useAppStore } from '../stores/app'
import { useSetStore } from '../stores/set'

const app = useAppStore()
const set = useSetStore()
const router = useRouter()

const mine = computed(() => app.orgs)
const ROLE_TEXT: Record<Org['role'], string> = { owner: 'Owner', admin: 'Admin', member: 'Member' }
const canEdit = (o: Org) => o.role === 'owner' || o.role === 'admin'

onMounted(() => {
  if (!app.isLocal && !app.needsLogin) app.loadOrgs()
})

/** The Set panel holds songs from the organization it was built in, so it starts empty in another. */
function leaveSetBehind(): boolean {
  if (set.dirty && set.entries.length) {
    if (!confirm("Switching organizations clears the set you haven't saved. Switch anyway?")) return false
  }
  set.clear()
  return true
}

async function open(o: Org, then?: string) {
  if (o.id !== app.orgId) {
    if (!leaveSetBehind()) return
    try {
      await app.switchOrg(o.id)
    } catch (e) {
      return app.fail(e)
    }
    if (!then) app.notify(`Now in ${o.name}`)
  }
  if (then) router.push(then)
}

// ---------------------------------------------------------------- rename
const names = reactive<Record<string, string>>({})
const nameFor = (o: Org) => names[o.id] ?? o.name
const renamed = (o: Org) => !!nameFor(o).trim() && nameFor(o).trim() !== o.name

async function rename(o: Org) {
  const name = nameFor(o).trim()
  try {
    await api.renameOrg(o.id, name)
    delete names[o.id]
    await app.loadLibraries()
    app.notify(`Renamed to "${name}"`)
  } catch (e) {
    app.fail(e)
  }
}

// ---------------------------------------------------------------- leave or delete
/** Why you can't leave, or '' when you can. */
function leaveBlocked(o: Org): string {
  if ((o.member_count ?? 2) <= 1) return "You're its only member. Delete it instead, or add someone first."
  return ''
}

/** Back to one of your other organizations, once this one is gone from your list. */
async function afterGone(o: Org, text: string) {
  if (o.id === app.orgId) {
    set.clear()
    app.orgId = ''
  }
  await app.loadLibraries()
  app.notify(text)
}

async function leave(o: Org) {
  if (!confirm(`Leave ${o.name}? You lose its libraries, sets and teams. Someone there can add you again.`)) return
  try {
    await api.leaveOrg(o.id)
    await afterGone(o, `You left ${o.name}`)
  } catch (e) {
    app.fail(e) // the only owner is told to make someone else an owner first
  }
}

const deletingId = ref('')
const deleteName = ref('')
const busy = ref(false)
const nameMatches = (o: Org) => deleteName.value.trim().toLowerCase() === o.name.trim().toLowerCase()

function startDelete(o: Org) {
  handingId.value = ''
  deletingId.value = deletingId.value === o.id ? '' : o.id
  deleteName.value = ''
}

async function remove(o: Org) {
  if (!nameMatches(o) || busy.value) return
  if (!confirm(`Delete ${o.name} and all of its libraries, songs, sets and teams? This can't be undone.`)) return
  busy.value = true
  try {
    await api.deleteOrg(o.id, deleteName.value.trim())
    deletingId.value = ''
    deleteName.value = ''
    await afterGone(o, `Deleted ${o.name}`)
  } catch (e) {
    app.fail(e)
  } finally {
    busy.value = false
  }
}

// ---------------------------------------------------------------- hand over
const handingId = ref('')
const handTo = ref('')
const candidates = ref<OrgMember[]>([])

async function startHandOver(o: Org) {
  deletingId.value = ''
  if (handingId.value === o.id) {
    handingId.value = ''
    return
  }
  handingId.value = o.id
  handTo.value = ''
  candidates.value = []
  try {
    candidates.value = (await api.orgMembers(o.id)).filter((m) => m.id !== app.user?.id)
  } catch (e) {
    app.fail(e)
  }
}

async function handOver(o: Org) {
  const to = candidates.value.find((m) => m.id === handTo.value)
  if (!to || busy.value) return
  const who = to.name || to.email
  if (!confirm(`Make ${who} the owner of ${o.name}? You'll stay in it as an admin, and ${who} can change that.`)) return
  busy.value = true
  try {
    await api.transferOrg(o.id, to.id)
    handingId.value = ''
    await app.loadLibraries()
    app.notify(`${who} now owns ${o.name}. You're an admin there.`)
  } catch (e) {
    app.fail(e)
  } finally {
    busy.value = false
  }
}

// ---------------------------------------------------------------- new organization
const newName = ref('')

async function create() {
  const name = newName.value.trim()
  if (!name || busy.value) return
  if (!leaveSetBehind()) return
  busy.value = true
  try {
    const made = await api.createOrg(name)
    newName.value = ''
    app.orgId = made.id
    await app.loadLibraries()
    app.notify(`Made ${made.name}. You're its owner, and you're working in it now.`)
  } catch (e) {
    app.fail(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="form-page">
    <div class="panel">
      <h2>Organizations</h2>
      <p v-if="app.isLocal" class="muted">Organizations are part of the online Redlark.</p>
      <template v-else>
        <p class="muted orgs-intro">
          An organization is a church or group with its own libraries, sets and teams. You can be in more than one,
          like two churches or a private one of your own.
          <template v-if="mine.length > 1">Switch between them with the name at the top of the page.</template>
        </p>

        <p v-if="!mine.length" class="muted">You're not in an organization yet. Make one below, or ask someone to add you to theirs.</p>

        <section v-for="o in mine" :key="o.id" class="org-card" :data-org="o.name">
          <div class="org-card-head">
            <template v-if="canEdit(o)">
              <input
                class="text-input org-card-name"
                :value="nameFor(o)"
                maxlength="255"
                :aria-label="`Name of ${o.name}`"
                @input="names[o.id] = ($event.target as HTMLInputElement).value"
                @keydown.enter="renamed(o) && rename(o)"
              />
              <button v-if="renamed(o)" class="btn small" @click="rename(o)">Rename</button>
            </template>
            <h3 v-else class="org-card-title">{{ o.name }}</h3>
            <span class="chip">{{ ROLE_TEXT[o.role] }}</span>
            <span v-if="o.id === app.orgId" class="chip current-chip">Working in it now</span>
          </div>
          <div class="muted org-card-meta">
            {{ o.member_count === 1 ? 'Just you' : `${o.member_count ?? 'Several'} people with a login` }}
          </div>
          <div class="org-card-actions">
            <button v-if="o.id !== app.orgId" class="btn secondary small" @click="open(o)">Work in it</button>
            <button class="btn secondary small" @click="open(o, '/org')">
              <Icon name="users" /> {{ canEdit(o) ? 'Teams and members' : 'Teams' }}
            </button>
            <button
              class="btn secondary small"
              :disabled="!!leaveBlocked(o)"
              :title="leaveBlocked(o)"
              @click="leave(o)"
            >
              Leave
            </button>
            <button v-if="o.role === 'owner' && (o.member_count ?? 2) > 1" class="btn secondary small" @click="startHandOver(o)">
              Hand over
            </button>
            <button v-if="o.role === 'owner'" class="btn secondary small danger-text" @click="startDelete(o)">
              <Icon name="trash" /> Delete
            </button>
          </div>
          <p v-if="leaveBlocked(o)" class="muted org-card-note">{{ leaveBlocked(o) }}</p>
          <div v-if="handingId === o.id" class="org-card-handover">
            <p class="muted">
              For when someone else takes over running it. They become its owner and you stay as an admin, so you can
              still help until they remove you or you leave. To hand it to someone new, add them on the Teams page first.
            </p>
            <div class="row">
              <select v-model="handTo" class="text-input" :aria-label="`New owner of ${o.name}`">
                <option value="" disabled>Pick the new owner</option>
                <option v-for="m in candidates" :key="m.id" :value="m.id">{{ m.name ? `${m.name} (${m.email})` : m.email }}</option>
              </select>
              <button class="btn" :disabled="busy || !handTo" @click="handOver(o)">Make them owner</button>
            </div>
          </div>
          <div v-if="deletingId === o.id" class="org-card-delete">
            <p class="muted">
              This removes all of its libraries, songs, sets, files and teams for everyone in it. Their accounts and
              other organizations stay. Type its name to delete it.
            </p>
            <div class="row">
              <input v-model="deleteName" class="text-input" :placeholder="o.name" :aria-label="`Type ${o.name} to delete it`" />
              <button class="btn danger" :disabled="busy || !nameMatches(o)" @click="remove(o)">Delete {{ o.name }}</button>
            </div>
          </div>
        </section>

        <h3>New organization</h3>
        <p class="muted">You'll be its owner, with a library to start. Your other organizations stay as they are.</p>
        <form class="row org-new" @submit.prevent="create">
          <input
            id="org-new-name"
            v-model="newName"
            class="text-input"
            maxlength="255"
            placeholder="Name, like My songs or Hope Church"
            aria-label="New organization's name"
          />
          <button type="submit" class="btn" :disabled="!newName.trim() || busy"><Icon name="plus" /> Create</button>
        </form>
      </template>
    </div>
  </div>
</template>

<style>
.orgs-intro {
  margin-top: -6px;
}

.org-card {
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 14px 16px;
  margin-bottom: 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.org-card-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.org-card-name {
  flex: 1 1 200px;
  min-width: 0;
  font-weight: 600;
}

.form-page .org-card h3.org-card-title {
  flex: 1 1 auto;
  margin: 0;
  padding: 0;
  border: 0;
}

.current-chip {
  background: var(--surface-2);
  color: var(--text-2);
}

.org-card-meta {
  font-size: 13px;
  margin-top: -4px;
}

.org-card-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.org-card-actions .danger-text {
  color: var(--danger-text);
}

.org-card-note {
  margin: -2px 0 0;
  font-size: 13px;
}

.org-card-handover .row,
.org-card-delete .row,
.org-new {
  flex-wrap: wrap;
}

.org-new .text-input {
  flex: 1 1 220px;
  min-width: 0;
}
</style>
