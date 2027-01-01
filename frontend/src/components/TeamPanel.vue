<script setup lang="ts">
// The set's team: who plays this set. Start from a preset team, then add or remove people for
// this week, or build it from scratch. Saved with the set (hosted app only).
import { computed, ref, watch } from 'vue'
import { api } from '../lib/api'
import type { Person, Team } from '../lib/types'
import { useAppStore } from '../stores/app'
import { useSetStore } from '../stores/set'
import Icon from './Icon.vue'

const app = useAppStore()
const set = useSetStore()
const teams = ref<Team[]>([])
const people = ref<Person[]>([])
const orgId = computed(() => app.library?.org_id || '')

async function load() {
  teams.value = []
  people.value = []
  if (app.isLocal || !orgId.value) return
  try {
    ;[teams.value, people.value] = await Promise.all([api.teams(orgId.value), api.people(orgId.value)])
  } catch {
    /* not critical */
  }
}

watch(() => [orgId.value, app.info?.mode], load, { immediate: true })

const notOnSet = computed(() => people.value.filter((p) => !set.roster.some((r) => r.id === p.id)))
const teamName = computed(() => teams.value.find((t) => t.id === set.rosterTeamId)?.name || '')

function pickTeam(e: Event) {
  const el = e.target as HTMLSelectElement
  const team = teams.value.find((t) => t.id === el.value)
  el.value = ''
  if (!team) return
  if (set.roster.length && !confirm(`Replace this set's team with ${team.name}?`)) return
  set.startFromTeam(team.id, team.people)
}

function pickPerson(e: Event) {
  const el = e.target as HTMLSelectElement
  const p = people.value.find((x) => x.id === el.value)
  el.value = ''
  if (p) set.addPerson(p)
}
</script>

<template>
  <div id="team" class="panel" :class="{ 'no-roster': app.isLocal || !orgId }">
    <h2>
      Team
      <small v-if="teamName" class="team-source">from {{ teamName }}</small>
    </h2>
    <template v-if="!app.isLocal && orgId">
      <div v-if="app.canEditSets" class="team-controls">
        <select class="text-input" aria-label="Start from a team" @change="pickTeam">
          <option value="">From a team…</option>
          <option v-for="t in teams" :key="t.id" :value="t.id">{{ t.name }} ({{ t.people.length }})</option>
        </select>
        <select class="text-input" aria-label="Add a person" :disabled="!notOnSet.length" @change="pickPerson">
          <option value="">Add a person…</option>
          <option v-for="p in notOnSet" :key="p.id" :value="p.id">{{ p.name }}</option>
        </select>
      </div>
      <ul class="object-list team-list">
        <li v-for="m in set.roster" :key="m.id" class="member">
          <span class="member-avatar" aria-hidden="true">{{ m.name.trim().charAt(0).toUpperCase() }}</span>
          <span class="member-name">{{ m.name }}</span>
          <span v-if="!m.user_id" class="role">guest</span>
          <button
            v-if="app.canEditSets"
            class="roster-remove"
            :aria-label="`Take ${m.name} off this set`"
            :title="`Take ${m.name} off this set`"
            @click="set.removePerson(m.id)"
          >
            <Icon name="xmark" />
          </button>
        </li>
        <li v-if="!set.roster.length" class="drop-hint">
          {{ app.canEditSets ? 'Pick a team or add people for this set.' : 'No one is on this set yet.' }}
        </li>
      </ul>
    </template>
    <ul v-else class="object-list team-list">
      <li v-if="app.library" class="drop-hint">
        {{ app.library.name }} · {{ app.library.kind === 'folder' ? 'OpenSong folder' : 'offline library' }}
      </li>
      <li v-else class="drop-hint">Pick a library to plan who plays.</li>
    </ul>
  </div>
</template>

<style>
#team {
  flex: 0 1 260px;
  min-height: 140px;
}

.team-list {
  min-height: 0;
  gap: 0;
}

.member {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 40px;
  padding: 0 4px;
  color: var(--text);
  border-bottom: 1px solid var(--border);
  flex-shrink: 0;
}

.member:last-child {
  border-bottom: 0;
}

.member-avatar {
  width: 26px;
  height: 26px;
  border-radius: 50%;
  background: var(--accent-soft);
  color: var(--accent-text);
  font-size: 12px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.member-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.member .role {
  color: var(--text-2);
  font-size: 12px;
  text-transform: capitalize;
}

.team-source {
  color: var(--text-2);
  font-size: 12px;
  font-weight: 400;
  margin-left: 6px;
}

.team-controls {
  display: flex;
  gap: 6px;
  margin-bottom: 6px;
}

.team-controls .text-input {
  flex: 1;
  min-width: 0;
}

.roster-remove {
  background: none;
  border: none;
  border-radius: var(--radius);
  color: var(--text-2);
  cursor: pointer;
  width: 28px;
  height: 28px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.roster-remove:hover {
  background: var(--hover-bg);
  color: var(--text);
}

.team-list .drop-hint {
  border: 0;
}
</style>
