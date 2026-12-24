<script setup lang="ts">
import { ref, watch } from 'vue'
import { api } from '../lib/api'
import { useAppStore } from '../stores/app'

const app = useAppStore()
const members = ref<{ id: string; name: string; email: string; role: string }[]>([])

async function load() {
  members.value = []
  if (app.isLocal || !app.libraryId) return
  try {
    members.value = (await api.members(app.libraryId)) as typeof members.value
  } catch {
    /* not critical */
  }
}

watch(() => [app.libraryId, app.info?.mode], load, { immediate: true })
</script>

<template>
  <div id="team" class="panel">
    <h2>Team</h2>
    <ul class="object-list team-list">
      <template v-if="!app.isLocal">
        <li v-for="m in members" :key="m.id" class="member">
          <span class="member-avatar" aria-hidden="true">{{ (m.name || m.email).trim().charAt(0).toUpperCase() }}</span>
          <span class="member-name">{{ m.name || m.email }}</span>
          <span class="role">{{ m.role }}</span>
        </li>
      </template>
      <li v-else class="drop-hint">
        {{ app.library?.name }} · {{ app.library?.kind === 'folder' ? 'OpenSong folder' : 'offline library' }}
      </li>
    </ul>
  </div>
</template>

<style>
#team {
  flex: 0 1 220px;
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

.team-list .drop-hint {
  border: 0;
}
</style>
