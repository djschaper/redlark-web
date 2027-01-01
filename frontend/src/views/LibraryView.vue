<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import Icon from '../components/Icon.vue'
import LibrarySelect from '../components/LibrarySelect.vue'
import { api } from '../lib/api'
import { useAppStore } from '../stores/app'

const app = useAppStore()

// ---------------------------------------------------------------- members
type Member = { id: string; name: string; email: string; role: string }
const members = ref<Member[]>([])
const memberEmail = ref('')
const memberRole = ref('editor')
const memberPassword = ref('')
const isOwner = computed(() => app.library?.role === 'owner')
// With email set up, someone new is emailed a link to choose their own password.
const emailOn = computed(() => !!app.info?.email_enabled)

async function loadMembers() {
  members.value = []
  if (app.isLocal || !app.libraryId) return
  try {
    members.value = (await api.members(app.libraryId)) as Member[]
  } catch (e) {
    app.fail(e)
  }
}
watch(() => app.libraryId, loadMembers, { immediate: true })

async function addMember() {
  try {
    const email = memberEmail.value.trim()
    const res = await api.addMember(app.libraryId, {
      email,
      role: memberRole.value,
      password: emailOn.value ? undefined : memberPassword.value,
    })
    memberEmail.value = memberPassword.value = ''
    if (res?.invited) app.notify(`Emailed ${email} a link to choose a password`)
    await loadMembers()
  } catch (e) {
    app.fail(e)
  }
}

async function setRole(m: Member, role: string) {
  try {
    await api.addMember(app.libraryId, { email: m.email, role })
    await loadMembers()
  } catch (e) {
    app.fail(e)
  }
}

async function removeMember(m: Member) {
  if (!confirm(`Remove ${m.email} from this library?`)) return
  try {
    await api.removeMember(app.libraryId, m.id)
    await loadMembers()
  } catch (e) {
    app.fail(e)
  }
}

async function newOnlineLibrary() {
  const name = prompt('Name for the new library')
  if (!name) return
  try {
    // In the organization picked in the top bar.
    const lib = await api.createLibrary({ name, org_id: app.orgId || undefined })
    await app.loadLibraries()
    app.libraryId = lib.id
  } catch (e) {
    app.fail(e)
  }
}
</script>

<template>
  <div class="form-page">
    <div class="panel">
      <h2>
        {{ app.library?.name || 'Library' }}
        <span class="spacer"></span>
        <button v-if="!app.isLocal" class="btn secondary" @click="newOnlineLibrary"><Icon name="plus" /> New library</button>
      </h2>
      <LibrarySelect class="page-library" />

      <template v-if="!app.isLocal">
        <h3>Who can use this library</h3>
        <p v-if="app.library?.org_name" class="muted">
          Admins of {{ app.library.org_name }} can use every library in it. Teams are on the
          <RouterLink to="/org">Teams page</RouterLink>.
        </p>
        <table class="data people-table">
          <thead>
            <tr><th>Name</th><th>Email</th><th>Role</th><th></th></tr>
          </thead>
          <tbody>
            <tr v-for="m in members" :key="m.id">
              <td class="person-name">{{ m.name }}</td>
              <td class="person-email">{{ m.email }}</td>
              <td class="person-role">
                <select v-if="isOwner" class="text-input" :value="m.role" @change="setRole(m, ($event.target as HTMLSelectElement).value)">
                  <option value="viewer">Viewer</option>
                  <option value="editor">Editor</option>
                  <option value="owner">Owner</option>
                </select>
                <span v-else>{{ m.role }}</span>
              </td>
              <td class="person-remove"><button v-if="isOwner" class="btn secondary" @click="removeMember(m)">Remove</button></td>
            </tr>
          </tbody>
        </table>
        <div v-if="isOwner" class="row people-add" style="margin: 10px 0 20px">
          <input v-model="memberEmail" class="text-input" type="email" placeholder="Email" />
          <select v-model="memberRole" class="text-input">
            <option value="viewer">Viewer — view & export</option>
            <option value="editor">Editor — edit songs & sets</option>
            <option value="owner">Owner — manage access</option>
          </select>
          <input v-if="!emailOn" v-model="memberPassword" class="text-input" type="text" placeholder="Starting password (new accounts)" />
          <button class="btn" @click="addMember">Add</button>
        </div>
        <p v-if="isOwner && emailOn" class="muted member-invite-note">
          Someone without a Redlark account gets an email with a link to choose their own password.
        </p>
      </template>
    </div>
  </div>
</template>
