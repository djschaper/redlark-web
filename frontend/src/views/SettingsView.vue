<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, type LocalSettings, type SyncPreview } from '../lib/api'
import type { LibraryInfo } from '../lib/types'
import { desktop } from '../lib/desktop'
import { capoChords, type CapoChords } from '../lib/capo'
import { chordColor, customChord, printChords, type ChordColor, type PrintChords } from '../lib/chordColor'
import { colorTheme, customAccent, customHeader, palette, pickTheme, PRESETS } from '../lib/colors'
import DeleteAccount from '../components/DeleteAccount.vue'
import { useAppStore } from '../stores/app'

const app = useAppStore()

// Colors and Chord color take effect at once and are kept on this device (lib/colors.ts).
const themeId = computed(() => colorTheme.value)
const current = computed(() => palette.value)
const accentPick = computed({ get: () => current.value.accent, set: (v: string) => (customAccent.value = v) })
const headerPick = computed({ get: () => current.value.header, set: (v: string) => (customHeader.value = v) })
const chord = computed({ get: () => chordColor.value, set: (v: ChordColor) => (chordColor.value = v) })
const chordPick = computed({ get: () => customChord.value, set: (v: string) => (customChord.value = v) })
const printing = computed({ get: () => printChords.value, set: (v: PrintChords) => (printChords.value = v) })
const withCapo = computed({ get: () => capoChords.value, set: (v: CapoChords) => (capoChords.value = v) })

const settings = ref<LocalSettings | null>(null)

// Your name, as other people see it on teams and in libraries (hosted app only).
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

// New local library form
const newName = ref('')
const newKind = ref<'folder' | 'sqlite'>('folder')
const newPath = ref('')

// Online connection
const onlineUrl = ref('')
const onlineEmail = ref('')
const onlinePassword = ref('')
const remoteLibs = ref<LibraryInfo[]>([])

// Sync
const syncing = ref<string>('')
const plan = ref<SyncPreview | null>(null)
const resolutions = ref<Record<string, string>>({})

const isDesktop = ref(false)
onMounted(async () => {
  await load()
  isDesktop.value = !!(await desktop())
})

async function browse() {
  const d = await desktop()
  const folder = d ? await d.pick_folder() : ''
  if (folder) newPath.value = folder
}

async function load() {
  if (!app.isLocal) return
  settings.value = await api.settings()
  onlineUrl.value = settings.value.online_url
}

async function savePrefs() {
  if (app.isLocal && settings.value) {
    settings.value = await api.updateSettings({
      theme: app.theme,
      display_mode: app.dark ? 'dark' : 'light',
      default_view: app.view,
    })
  }
  app.notify('Saved')
}

async function addLibrary() {
  try {
    await api.createLibrary({ name: newName.value || (newKind.value === 'folder' ? 'OpenSong' : 'My library'), kind: newKind.value, path: newPath.value })
    newName.value = newPath.value = ''
    await load()
    await app.loadLibraries()
    app.notify('Library added')
  } catch (e) {
    app.fail(e)
  }
}

async function updateLib(id: string, data: { name?: string; set_song_path?: string; path?: string }) {
  try {
    await api.updateLibrary(id, data)
    await app.loadLibraries()
  } catch (e) {
    app.fail(e)
  }
}

async function removeLib(id: string) {
  if (!confirm('Remove this library from Redlark? Its files are not deleted.')) return
  await api.deleteLibrary(id)
  await load()
  await app.loadLibraries()
}

async function connect() {
  try {
    await api.syncConnect(onlineUrl.value, onlineEmail.value, onlinePassword.value)
    onlinePassword.value = ''
    await load()
    remoteLibs.value = await api.syncRemoteLibraries()
    app.notify('Connected to your online account')
  } catch (e) {
    app.fail(e)
  }
}

async function loadRemote() {
  try {
    remoteLibs.value = await api.syncRemoteLibraries()
  } catch (e) {
    app.fail(e)
  }
}

async function link(libId: string, remoteId: string) {
  await api.syncLink(libId, remoteId)
  await load()
}

async function previewSync(libId: string) {
  syncing.value = libId
  plan.value = null
  resolutions.value = {}
  try {
    plan.value = await api.syncPreview(libId)
  } catch (e) {
    app.fail(e)
    syncing.value = ''
  }
}

async function applySync() {
  try {
    const res = await api.syncApply(syncing.value, resolutions.value)
    app.notify(`Sync done: ${res.pushed} sent, ${res.pulled} received, ${res.skipped} skipped`)
    plan.value = null
    syncing.value = ''
    await load()
    await app.loadSongs()
  } catch (e) {
    app.fail(e)
  }
}

async function newFromOnline(remote: LibraryInfo) {
  try {
    const lib = await api.createLibrary({ name: remote.name, kind: 'sqlite' })
    await api.syncLink(lib.id, remote.id)
    await api.syncApply(lib.id, {}, 'pull')
    await load()
    await app.loadLibraries()
    app.notify(`Downloaded "${remote.name}" for offline use`)
  } catch (e) {
    app.fail(e)
  }
}

async function openWebsite() {
  const url = settings.value?.online_url
  if (!url) return
  const d = await desktop()
  if (d) await d.open_external(url)
  else window.open(url, '_blank', 'noopener')
}
</script>

<template>
  <div class="form-page">
    <div v-if="!app.isLocal && app.user" class="panel account-panel">
      <h2>Your account</h2>
      <form class="field" @submit.prevent="saveName">
        <label class="label" for="my-name">Name</label>
        <div class="row">
          <input id="my-name" v-model="myName" class="text-input" type="text" maxlength="255" autocomplete="name" required />
          <button class="btn" type="submit" :disabled="savingName || !myName.trim() || myName.trim() === app.user.name">Save name</button>
        </div>
        <small class="muted">Shown to other people on teams, in set rosters and in libraries. You sign in as
          {{ app.user.email }}.</small>
      </form>
      <DeleteAccount />
    </div>
    <div class="panel">
      <h2>Settings</h2>

      <div class="field">
        <span class="label" id="theme-label">Theme</span>
        <div class="segmented" role="group" aria-labelledby="theme-label">
          <button type="button" :aria-pressed="app.theme === 'system'" @click="app.theme = 'system'">System</button>
          <button type="button" :aria-pressed="app.theme === 'light'" @click="app.theme = 'light'">Light</button>
          <button type="button" :aria-pressed="app.theme === 'dark'" @click="app.theme = 'dark'">Dark</button>
        </div>
        <small class="muted">System follows your device's light or dark setting. The moon button on a song also switches it.</small>
      </div>
      <div class="field">
        <span class="label" id="view-label">Default song view</span>
        <div class="segmented" role="group" aria-labelledby="view-label">
          <button type="button" :aria-pressed="app.view === 'chords'" @click="app.view = 'chords'">Chords</button>
          <button type="button" :aria-pressed="app.view === 'lyrics'" @click="app.view = 'lyrics'">Lyrics only</button>
        </div>
      </div>
      <div class="field">
        <span class="label" id="colors-label">Colors</span>
        <div class="swatches" role="group" aria-labelledby="colors-label">
          <button v-for="p in PRESETS" :key="p.id" type="button" class="swatch" :aria-pressed="themeId === p.id"
            @click="pickTheme(p.id)">
            <span class="swatch-chip" :style="{ background: p.header }"><span :style="{ background: p.accent }"></span></span>
            {{ p.name }}
          </button>
          <button type="button" class="swatch" :aria-pressed="themeId === 'custom'" @click="pickTheme('custom')">
            <span class="swatch-chip" :style="{ background: current.header }"><span :style="{ background: current.accent }"></span></span>
            Custom
          </button>
        </div>
        <div v-if="themeId === 'custom'" class="row color-picks">
          <label class="color-pick"><input v-model="accentPick" type="color" /> Accent</label>
          <label class="color-pick"><input v-model="headerPick" type="color" /> Header bar</label>
        </div>
        <small class="muted">The accent is for buttons, links, highlights and chords, and the header color is the bar
          at the top. Redlark adjusts both for dark mode and keeps text readable. Saved on this device.</small>
      </div>
      <div class="field">
        <span class="label" id="chord-color-label">Chord color</span>
        <div class="segmented" role="group" aria-labelledby="chord-color-label">
          <button type="button" :aria-pressed="chord === 'accent'" @click="chord = 'accent'">Accent</button>
          <button type="button" :aria-pressed="chord === 'plain'" @click="chord = 'plain'">Same as lyrics</button>
          <button type="button" :aria-pressed="chord === 'custom'" @click="chord = 'custom'">Custom</button>
        </div>
        <div v-if="chord === 'custom'"><label class="color-pick"><input v-model="chordPick" type="color" /> Chords</label></div>
        <div class="chord-sample" :class="{ plain: chord === 'plain' }" aria-hidden="true">
          <div><b>G</b>{{ '\u00a0'.repeat(13) }}<b>D/F#</b>{{ '\u00a0'.repeat(4) }}<b>Em</b></div>
          <div>Amazing grace, how sweet the sound</div>
        </div>
        <span class="label sub-label" id="print-chords-label">Chords in printouts, PDFs and exported pages</span>
        <div class="segmented" role="group" aria-labelledby="print-chords-label">
          <button type="button" :aria-pressed="printing === 'black'" @click="printing = 'black'">Black</button>
          <button type="button" :aria-pressed="printing === 'screen'" @click="printing = 'screen'">Same as screen</button>
        </div>
        <small class="muted">Black suits printing in black and white, and the screen keeps its chord color. Saved on this
          device.</small>
      </div>
      <div class="field">
        <span class="label" id="capo-chords-setting">Songs with a capo</span>
        <div class="segmented" role="group" aria-labelledby="capo-chords-setting">
          <button type="button" :aria-pressed="withCapo === 'capo'" @click="withCapo = 'capo'">Capo chords</button>
          <button type="button" :aria-pressed="withCapo === 'both'" @click="withCapo = 'both'">Capo and actual chords</button>
        </div>
        <small class="muted">With a capo on, the song preview shows the chord shapes to play, in another color as a
          reminder. Capo and actual chords adds the chords as they sound, in brackets. Tap the capo above a song to
          change it. Saved on this device.</small>
      </div>
      <div class="row"><button class="btn" @click="savePrefs">Save</button></div>

      <p v-if="!app.isLocal" class="muted">
        Libraries, what this device keeps for use offline, and which library opens first are on the
        <RouterLink to="/libraries">Libraries</RouterLink> page.
      </p>

      <template v-if="app.isLocal && settings">
        <h3>Libraries on this computer</h3>
        <table class="data">
          <tr><th>Name</th><th>Location</th><th>Sets song path</th><th>Online</th><th></th></tr>
          <tr v-for="lib in settings.libraries" :key="lib.id">
            <td><input class="text-input" :value="lib.name" @change="updateLib(lib.id, { name: ($event.target as HTMLInputElement).value })" /></td>
            <td>
              <span class="muted">{{ lib.kind === 'folder' ? 'OpenSong folder' : 'Database' }}</span><br />
              <input v-if="lib.kind === 'folder'" class="text-input path" :value="lib.path"
                @change="updateLib(lib.id, { path: ($event.target as HTMLInputElement).value })" />
              <small v-else class="muted">{{ lib.path }}</small>
            </td>
            <td>
              <input v-if="lib.kind === 'folder'" class="text-input" style="width: 6em" :value="lib.set_song_path"
                @change="updateLib(lib.id, { set_song_path: ($event.target as HTMLInputElement).value })" />
            </td>
            <td>
              <template v-if="lib.remote_library_id">
                <button class="btn" @click="previewSync(lib.id)">Sync</button>
                <div class="muted"><small>{{ lib.last_sync ? 'Last: ' + new Date(lib.last_sync).toLocaleString() : 'Never synced' }}</small></div>
              </template>
              <select v-else-if="remoteLibs.length" class="text-input" @change="link(lib.id, ($event.target as HTMLSelectElement).value)">
                <option value="">Link to…</option>
                <option v-for="r in remoteLibs" :key="r.id" :value="r.id">{{ r.name }}</option>
              </select>
            </td>
            <td><button class="btn secondary" @click="removeLib(lib.id)">Remove</button></td>
          </tr>
        </table>

        <div class="field" style="margin-top: 14px">
          <span class="label">Add a library</span>
          <div class="row">
            <select v-model="newKind" class="text-input">
              <option value="folder">OpenSong folder</option>
              <option value="sqlite">New empty library</option>
            </select>
            <input v-model="newName" class="text-input" placeholder="Name" />
            <input v-if="newKind === 'folder'" v-model="newPath" class="text-input path" placeholder="Folder containing Songs and Sets" />
            <button v-if="newKind === 'folder' && isDesktop" class="btn secondary" @click="browse">Browse…</button>
            <button class="btn" @click="addLibrary">Add</button>
          </div>
        </div>

        <h3>Sync with an online account</h3>
        <p class="muted">
          <small>Link a library on this computer to one of your online libraries to sync songs and sets both
          ways. Redlark itself always runs from this computer.</small>
        </p>
        <div class="field">
          <div class="row">
            <input v-model="onlineUrl" class="text-input path" placeholder="https://redlark.example.org" />
            <input v-model="onlineEmail" class="text-input" type="email" placeholder="Email" />
            <input v-model="onlinePassword" class="text-input" type="password" placeholder="Password" />
            <button class="btn" @click="connect">Connect</button>
          </div>
          <small v-if="settings.remote_token" class="muted">
            Connected to {{ settings.online_url }} ·
            <a href="#" @click.prevent="loadRemote">show online libraries</a> ·
            <a href="#" @click.prevent="openWebsite">open website in browser</a>
          </small>
        </div>
        <div v-if="remoteLibs.length" class="field">
          <span class="label">Online libraries</span>
          <div v-for="r in remoteLibs" :key="r.id" class="row">
            <span>{{ r.name }} <small class="muted">({{ r.role }})</small></span>
            <button class="btn secondary" @click="newFromOnline(r)">Download for offline use</button>
          </div>
        </div>
        <div v-if="plan" class="sync-plan">
          <h2>Sync preview</h2>
          <p>
            {{ plan.summary.push }} to send · {{ plan.summary.pull }} to receive ·
            {{ plan.summary.conflict }} conflicts · {{ plan.summary.same }} unchanged
          </p>
          <table class="data" v-if="plan.entries.length">
            <tr><th>Item</th><th>Action</th></tr>
            <tr v-for="e in plan.entries" :key="e.key">
              <td>{{ e.kind === 'set' ? 'Set: ' : e.kind === 'attachment' ? 'File: ' : '' }}{{ e.title }}</td>
              <td>
                <template v-if="e.action === 'conflict'">
                  <select v-model="resolutions[e.key]" class="text-input">
                    <option :value="undefined">Skip (changed on both sides)</option>
                    <option value="local">Keep this computer's version</option>
                    <option value="remote">Keep the online version</option>
                  </select>
                </template>
                <template v-else>{{ e.action === 'push' ? 'Send to online' : 'Get from online' }}</template>
              </td>
            </tr>
          </table>
          <div class="row" style="margin-top: 10px">
            <button class="btn" @click="applySync">Sync now</button>
            <button class="btn secondary" @click="plan = null; syncing = ''">Cancel</button>
          </div>
        </div>
      </template>

      <p class="muted" style="margin-top: 24px"><small>Redlark {{ app.info?.version }}<template v-if="!app.isLocal">
        · <RouterLink to="/privacy">Privacy policy</RouterLink> · <RouterLink to="/terms">Terms of use</RouterLink></template></small></p>
    </div>
  </div>
</template>

<style>
.account-panel #my-name {
  flex: 1;
  max-width: 320px;
}

.text-input.path {
  min-width: 260px;
  flex: 1;
}

.swatches {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.swatch {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-height: var(--control-h);
  padding: 4px 12px 4px 4px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: var(--surface);
  color: var(--text);
  font-weight: 500;
  cursor: pointer;
}

.swatch:hover {
  border-color: var(--border-strong);
}

.swatch[aria-pressed='true'] {
  border-color: var(--accent);
  box-shadow: 0 0 0 2px var(--focus-ring);
  font-weight: 600;
}

/* The header color, with the accent as a dot in the middle. */
.swatch-chip {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  box-sizing: border-box;
  border: 1px solid rgba(0, 0, 0, 0.12);
}

.swatch-chip span {
  width: 14px;
  height: 14px;
  border-radius: 50%;
  box-shadow: 0 0 0 2px rgba(255, 255, 255, 0.85);
}

.color-picks {
  margin-top: 8px;
}

.color-pick {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  margin-right: 16px;
  margin-top: 8px;
  cursor: pointer;
}

.color-pick input[type='color'] {
  width: 40px;
  height: 32px;
  padding: 2px;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius);
  background: var(--surface);
  cursor: pointer;
}

.chord-sample {
  margin-top: 10px;
  padding: 10px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--sheet-bg);
  color: var(--sheet-fg);
  font-size: 15px;
  white-space: nowrap;
  overflow: hidden;
}

.chord-sample b {
  color: var(--sheet-chord, var(--accent));
}

.chord-sample.plain b {
  color: inherit;
}

.sub-label {
  display: block;
  margin-top: 12px;
}

.sync-plan {
  margin-top: 20px;
  border: 1px solid var(--border);
  background: var(--surface-2);
  border-radius: var(--radius-lg);
  padding: 16px;
}

.sync-plan h2 {
  font-size: 16px;
  font-weight: 600;
  margin: 0 0 8px;
}

@media (max-width: 700px) {
  table.data,
  table.data tbody,
  table.data tr,
  table.data td {
    display: block;
    width: 100%;
    box-sizing: border-box;
  }
  table.data th {
    display: none;
  }
  table.data tr {
    border-bottom: 2px solid var(--item-border);
    padding: 6px 0;
  }
  .text-input.path {
    min-width: 0;
    width: 100%;
  }
}
</style>
