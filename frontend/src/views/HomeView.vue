<script setup lang="ts">
// Songs | Set + Team | Preview. Below 900px the panels become tabs with a bottom bar.
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import Icon from '../components/Icon.vue'
import PreviewPanel from '../components/PreviewPanel.vue'
import SetPanel from '../components/SetPanel.vue'
import SongList from '../components/SongList.vue'
import TeamPanel from '../components/TeamPanel.vue'
import { useAppStore } from '../stores/app'
import { useSetStore } from '../stores/set'

const props = defineProps<{ openSets?: boolean }>()

type Tab = 'songs' | 'set' | 'preview'
const tab = ref<Tab>(props.openSets ? 'set' : 'songs')
const set = useSetStore()
const app = useAppStore()
const router = useRouter()

const narrow = ref(false)
const mq = window.matchMedia('(max-width: 900px)')
const update = () => (narrow.value = mq.matches)
// Ctrl/Cmd+K jumps to the song search (switching to the Songs tab on narrow screens).
async function onSearchShortcut(e: KeyboardEvent) {
  if (!(e.ctrlKey || e.metaKey) || e.altKey || e.shiftKey || e.key.toLowerCase() !== 'k') return
  e.preventDefault()
  tab.value = 'songs'
  await nextTick()
  const box = document.getElementById('song-searchbox') as HTMLInputElement | null
  box?.focus()
  box?.select()
}

onMounted(() => {
  update()
  mq.addEventListener('change', update)
  document.addEventListener('keydown', onSearchShortcut)
})
onUnmounted(() => {
  mq.removeEventListener('change', update)
  document.removeEventListener('keydown', onSearchShortcut)
})

const showPreview = () => {
  if (narrow.value) tab.value = 'preview'
}
// A tag clicked in the song view: search the song list for it (showing the list on narrow screens).
function searchTag(tag: string) {
  app.songSearch = tag
  // Searching names or artists wouldn't find the tag, so look in the tags instead.
  if (app.songSearchField === 'name' || app.songSearchField === 'artist') app.songSearchField = 'tag'
  if (narrow.value) tab.value = 'songs'
}
const count = computed(() => set.entries.length)
</script>

<template>
  <div class="home" :class="['tab-' + tab]">
    <SongList class="tab-songs-panel" @preview="showPreview" @new-song="router.push({ name: 'new-song' })" />
    <div id="set-team" class="tab-set-panel">
      <SetPanel :show-open="openSets" @preview="showPreview" />
      <TeamPanel />
    </div>
    <PreviewPanel class="tab-preview-panel" @search-tag="searchTag" />

    <nav class="tab-bar">
      <button :class="{ active: tab === 'songs' }" :aria-current="tab === 'songs' ? 'page' : undefined" @click="tab = 'songs'">
        <i class="tab-icon"><Icon name="music" /></i><span>Songs</span>
      </button>
      <button :class="{ active: tab === 'set' }" :aria-current="tab === 'set' ? 'page' : undefined" @click="tab = 'set'">
        <i class="tab-icon"><Icon name="list" /></i><span>Set</span><b v-if="count" class="badge">{{ count }}</b>
      </button>
      <button :class="{ active: tab === 'preview' }" :aria-current="tab === 'preview' ? 'page' : undefined" @click="tab = 'preview'">
        <i class="tab-icon"><Icon name="fileLines" /></i><span>Song</span>
      </button>
    </nav>
  </div>
</template>

<style>
.home {
  display: flex;
  flex: 1;
  min-width: 0;
  min-height: 0;
  height: 100%;
}

#set-team {
  width: 320px;
  min-width: 320px;
  display: flex;
  flex-direction: column;
}

.tab-bar {
  display: none;
}

@media (max-width: 900px) {
  /* One panel at a time; ids beat the panels' own #id rules. */
  .home #songs,
  .home #set-team,
  .home #preview {
    display: none;
  }
  .home.tab-songs #songs,
  .home.tab-preview #preview,
  .home.tab-set #set-team {
    display: flex;
    flex: 1;
    width: auto;
    min-width: 0;
  }
  /* The set's team shows under the set; offline libraries have no team, so it stays hidden there. */
  .home.tab-set #team {
    flex: 0 1 auto;
    max-height: 42%;
  }
  .home.tab-set #team.no-roster {
    display: none;
  }

  .tab-bar {
    display: flex;
    position: fixed;
    left: 0;
    right: 0;
    bottom: 0;
    height: var(--tab-bar-height);
    box-sizing: border-box;
    background: var(--header-bg);
    z-index: 40;
    padding-bottom: var(--tab-bar-inset);
  }
  .tab-bar button {
    flex: 1;
    background: none;
    border: none;
    color: var(--header-muted);
    font-size: 19px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 3px;
    position: relative;
    cursor: pointer;
  }
  .tab-bar button span {
    font-size: 11px;
    font-weight: 600;
  }
  .tab-icon {
    display: inline-flex;
    padding: 3px 16px;
    border-radius: 999px;
    font-style: normal;
  }
  .tab-bar button.active {
    color: var(--header-text);
  }
  .tab-bar button.active .tab-icon {
    background: rgba(255, 255, 255, 0.16);
  }
  .badge {
    position: absolute;
    top: 5px;
    left: calc(50% + 10px);
    min-width: 18px;
    height: 18px;
    box-sizing: border-box;
    background: #2a95cf;
    color: #ffffff;
    font-size: 11px;
    border-radius: 9px;
    padding: 0 5px;
    display: flex;
    align-items: center;
    justify-content: center;
  }
}
</style>
