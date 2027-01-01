import type {
  AdminOrg,
  AdminUser,
  AppInfo,
  Attachment,
  BlockedEmail,
  DeletePlan,
  ExportFormat,
  FeedbackItem,
  FeedbackKind,
  LibraryCopied,
  LibraryInfo,
  Org,
  OrgMember,
  OrgRole,
  Person,
  Roster,
  Team,
  SetSummary,
  SongPayload,
  SongSetData,
  SongSummary,
  TagCount,
  Theme,
  ViewMode,
} from './types'
import { highlightChordsInExports } from './chordColor'
import { exportChordColors } from './colors'
import { FROM_DEVICE_HEADER, SOURCE_EVENT } from './offline'

/** Shown when a request can't reach the server at all (no signal, or the server is down). */
export const OFFLINE_MESSAGE = "You're offline. Changes can't be saved until you're back online."

/** fetch, with a plain message when there's no connection, and word to the page of where the answer came from. */
async function send(url: string, init: RequestInit): Promise<Response> {
  let res: Response
  try {
    res = await fetch(url, init)
  } catch {
    if (typeof window !== 'undefined') window.dispatchEvent(new CustomEvent(SOURCE_EVENT, { detail: true }))
    throw new ApiError(0, OFFLINE_MESSAGE)
  }
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent(SOURCE_EVENT, { detail: res.headers.has(FROM_DEVICE_HEADER) }))
  }
  return res
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(method: string, url: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, credentials: 'same-origin', headers: {} }
  if (body instanceof FormData) {
    init.body = body
  } else if (body !== undefined) {
    init.body = JSON.stringify(body)
    ;(init.headers as Record<string, string>)['content-type'] = 'application/json'
  }
  const res = await send(url, init)
  if (!res.ok) {
    let detail = res.statusText
    try {
      const data = await res.json()
      detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, detail)
  }
  if (res.status === 204) return undefined as T
  const type = res.headers.get('content-type') || ''
  return (type.includes('application/json') ? res.json() : res.blob()) as Promise<T>
}

const lib = (id: string) => `/api/libraries/${encodeURIComponent(id)}`
const enc = encodeURIComponent
const org = (id: string) => `/api/orgs/${encodeURIComponent(id)}`

export interface SongInput {
  title: string
  author: string
  copyright: string
  ccli: string
  key: string
  tempo: string
  time_sig: string
  capo: string
  link_youtube: string
  notes: string
  lyrics: string
  tags?: string[]
  chordpro?: string | null
}

export interface ExportRequest {
  format: ExportFormat
  mode?: ViewMode
  items?: { song_id: string; key: string }[]
  set_id?: string
  all?: boolean
  name?: string
  combine?: boolean
  numbered?: boolean
  print_layout?: boolean
  /** PDF/HTML: chords in the highlight colour. Defaults to this device's Chord color setting. */
  highlight_chords?: boolean
}

export interface DownloadedFile {
  blob: Blob
  filename: string
}

async function download(method: string, url: string, body?: unknown): Promise<DownloadedFile> {
  const init: RequestInit = { method, credentials: 'same-origin' }
  if (body !== undefined) {
    init.body = JSON.stringify(body)
    init.headers = { 'content-type': 'application/json' }
  }
  const res = await send(url, init)
  if (!res.ok) {
    let detail = res.statusText
    try {
      detail = (await res.json()).detail
    } catch {
      /* ignore */
    }
    throw new ApiError(res.status, detail)
  }
  const cd = res.headers.get('content-disposition') || ''
  const m = /filename\*=UTF-8''([^;]+)/.exec(cd) || /filename="?([^";]+)"?/.exec(cd)
  return { blob: await res.blob(), filename: m ? decodeURIComponent(m[1]) : 'download' }
}

/** Settings > Chord color and Colors, for printouts, PDFs and exported pages (black when set so). */
function chordOptions(): { highlight_chords: boolean; chord_color?: string; chord_color_dark?: string } {
  const on = highlightChordsInExports()
  const colors = on ? exportChordColors() : null
  return colors ? { highlight_chords: on, chord_color: colors[0], chord_color_dark: colors[1] } : { highlight_chords: on }
}

function chordQuery(): string {
  return Object.entries(chordOptions())
    .map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`)
    .join('&')
}

/** A sign-in email change waiting for the link sent to the new address (GET /api/auth/email-change). */
export interface PendingEmailChange {
  email: string
  expires_at: string
}

/** What deleting your account would do (GET /api/auth/me/deletion). */
export interface DeletionPlan {
  delete_orgs: { id: string; name: string; libraries: string[] }[]
  leave_orgs: { id: string; name: string }[]
  blockers: string[]
}

export const api = {
  info: () => request<AppInfo>('GET', '/api/info'),
  login: (email: string, password: string) => request<{ user: AppInfo['user'] }>('POST', '/api/auth/login', { email, password }),
  /** Signs in right away, or, when the server sends email, answers `verify` and waits for the emailed link. */
  signup: (data: { email: string; password: string; name: string; library_name: string }) =>
    request<{ user?: AppInfo['user']; verify?: boolean }>('POST', '/api/auth/signup', data),
  resendVerification: (email: string) => request<void>('POST', '/api/auth/resend-verification', { email }),
  verifyEmail: (token: string) => request<{ user: AppInfo['user'] }>('POST', '/api/auth/verify-email', { token }),
  forgotPassword: (email: string) => request<void>('POST', '/api/auth/forgot-password', { email }),
  resetPassword: (token: string, password: string) =>
    request<{ user: AppInfo['user'] }>('POST', '/api/auth/reset-password', { token, password }),
  logout: () => request<void>('POST', '/api/auth/logout'),
  updateMe: (data: { name: string }) => request<{ user: AppInfo['user'] }>('PATCH', '/api/auth/me', data),
  deletionPlan: () => request<DeletionPlan>('GET', '/api/auth/me/deletion'),
  deleteMe: (password: string) => request<void>('DELETE', '/api/auth/me', { password }),
  changePassword: (current_password: string, new_password: string) =>
    request<{ user: AppInfo['user']; signed_out: number }>('POST', '/api/auth/change-password', { current_password, new_password }),
  emailChange: () => request<{ pending: PendingEmailChange | null }>('GET', '/api/auth/email-change'),
  requestEmailChange: (current_password: string, new_email: string) =>
    request<{ pending: PendingEmailChange | null }>('POST', '/api/auth/email-change', { current_password, new_email }),
  cancelEmailChange: () => request<void>('DELETE', '/api/auth/email-change'),
  confirmEmailChange: (token: string) =>
    request<{ user: AppInfo['user']; old_email: string }>('POST', '/api/auth/confirm-email-change', { token }),
  mySessions: () => request<{ others: number }>('GET', '/api/auth/sessions'),
  signOutOthers: () => request<{ signed_out: number }>('POST', '/api/auth/sessions/sign-out-others'),

  sendFeedback: (data: { kind: FeedbackKind; message: string; page: string; app_version: string }) =>
    request<FeedbackItem>('POST', '/api/feedback', data),
  /** Site admins only. */
  feedback: (status: 'open' | 'resolved' | 'all' = 'open') =>
    request<{ items: FeedbackItem[]; open: number }>('GET', `/api/feedback?status=${status}`),
  resolveFeedback: (id: number, resolved: boolean) =>
    request<FeedbackItem>('PATCH', `/api/feedback/${id}`, { resolved }),

  /** Every library you can open; with an organization, just its libraries. */
  libraries: (orgId?: string) =>
    request<LibraryInfo[]>('GET', orgId ? `/api/libraries?org_id=${enc(orgId)}` : '/api/libraries'),
  createLibrary: (data: { name: string; kind?: string; path?: string; set_song_path?: string; org_id?: string }) =>
    request<LibraryInfo>('POST', '/api/libraries', data),
  updateLibrary: (id: string, data: { name?: string; set_song_path?: string; path?: string }) =>
    request<LibraryInfo>('PATCH', lib(id), data),
  /** Desktop app: forget a library. Hosted app: delete it for everyone, with its name typed again. */
  deleteLibrary: (id: string, name = '') => request<void>('DELETE', lib(id), name ? { name } : undefined),
  /** Copy a library (songs, sets and files) into another of your organizations, as a new library you own. */
  copyLibrary: (id: string, data: { org_id: string; name?: string }) =>
    request<LibraryCopied>('POST', `${lib(id)}/copy`, data),
  members: (id: string) => request<(AppInfo['user'] & { role: string })[]>('GET', `${lib(id)}/members`),
  addMember: (id: string, data: { email: string; role: string; password?: string; name?: string }) =>
    request<{ invited?: boolean }>('POST', `${lib(id)}/members`, data),
  removeMember: (id: string, userId: string) => request<void>('DELETE', `${lib(id)}/members/${enc(userId)}`),

  // Site admins only (the Admin page).
  adminUsers: () => request<AdminUser[]>('GET', '/api/admin/users'),
  adminOrgs: () => request<AdminOrg[]>('GET', '/api/admin/orgs'),
  adminCreateUser: (data: {
    email: string
    password: string
    name?: string
    org_name?: string
    library_name?: string
    org_id?: string
    role?: OrgRole
    is_admin?: boolean
  }) => request<AdminUser>('POST', '/api/admin/users', data),
  adminUpdateUser: (id: string, data: { name?: string; disabled?: boolean; is_admin?: boolean }) =>
    request<AdminUser>('PATCH', `/api/admin/users/${enc(id)}`, data),
  adminSetPassword: (id: string, password: string) =>
    request<void>('PUT', `/api/admin/users/${enc(id)}/password`, { password }),
  adminAddToOrg: (orgId: string, data: { user_id: string; role: OrgRole }) =>
    request<AdminOrg>('POST', `/api/admin/orgs/${enc(orgId)}/members`, data),
  adminDeletePlan: (id: string) => request<DeletePlan>('GET', `/api/admin/users/${enc(id)}/delete-plan`),
  adminDeleteUser: (id: string) => request<DeletePlan>('DELETE', `/api/admin/users/${enc(id)}`),
  adminBlockedEmails: () => request<BlockedEmail[]>('GET', '/api/admin/email-suppressions'),
  adminAllowEmail: (email: string) => request<void>('POST', '/api/admin/email-suppressions/allow', { email }),

  orgs: () => request<Org[]>('GET', '/api/orgs'),
  /** A new organization with you as owner, and its first library. */
  createOrg: (name: string) => request<Org>('POST', '/api/orgs', { name }),
  /** Delete an organization and everything in it (owners), with its name typed again. */
  deleteOrg: (orgId: string, name: string) => request<void>('DELETE', `${org(orgId)}`, { name }),
  leaveOrg: (orgId: string) => request<void>('POST', `${org(orgId)}/leave`),
  /** Hand the organization to another member (owners): they become owner, you become an admin. */
  transferOrg: (orgId: string, userId: string) => request<{ role: OrgRole }>('POST', `${org(orgId)}/transfer`, { user_id: userId }),
  /** The org's home for sets made with "All libraries" picked (made on first use). */
  sharedSets: (orgId: string) => request<{ library_id: string }>('POST', `${org(orgId)}/shared-sets`),
  renameOrg: (orgId: string, name: string) => request<Org>('PATCH', `${org(orgId)}`, { name }),
  orgMembers: (orgId: string) => request<OrgMember[]>('GET', `${org(orgId)}/members`),
  addOrgMember: (orgId: string, data: { email: string; role: OrgRole; password?: string; name?: string }) =>
    request<OrgMember & { invited?: boolean }>('POST', `${org(orgId)}/members`, data),
  removeOrgMember: (orgId: string, userId: string) => request<void>('DELETE', `${org(orgId)}/members/${enc(userId)}`),
  people: (orgId: string) => request<Person[]>('GET', `${org(orgId)}/people`),
  addPerson: (orgId: string, name: string) => request<Person>('POST', `${org(orgId)}/people`, { name }),
  renamePerson: (orgId: string, personId: string, name: string) =>
    request<Person>('PATCH', `${org(orgId)}/people/${enc(personId)}`, { name }),
  deletePerson: (orgId: string, personId: string) => request<void>('DELETE', `${org(orgId)}/people/${enc(personId)}`),
  teams: (orgId: string) => request<Team[]>('GET', `${org(orgId)}/teams`),
  createTeam: (orgId: string, data: { name: string; person_ids: string[] }) =>
    request<Team>('POST', `${org(orgId)}/teams`, data),
  updateTeam: (orgId: string, teamId: string, data: { name: string; person_ids: string[] }) =>
    request<Team>('PUT', `${org(orgId)}/teams/${enc(teamId)}`, data),
  deleteTeam: (orgId: string, teamId: string) => request<void>('DELETE', `${org(orgId)}/teams/${enc(teamId)}`),
  roster: (libId: string, setId: string) => request<Roster>('GET', `${lib(libId)}/sets/${enc(setId)}/roster`),
  /** person_ids null with a team_id copies that team's people. */
  saveRoster: (libId: string, setId: string, data: { team_id: string | null; person_ids: string[] | null }) =>
    request<Roster>('PUT', `${lib(libId)}/sets/${enc(setId)}/roster`, data),

  songs: (libId: string) => request<SongSummary[]>('GET', `${lib(libId)}/songs`),
  tags: (libId: string) => request<TagCount[]>('GET', `${lib(libId)}/tags`),
  song: (libId: string, songId: string) => request<SongPayload>('GET', `${lib(libId)}/songs/${enc(songId)}`),
  createSong: (libId: string, data: SongInput) => request<SongPayload>('POST', `${lib(libId)}/songs`, data),
  updateSong: (libId: string, songId: string, data: SongInput) =>
    request<SongPayload>('PUT', `${lib(libId)}/songs/${enc(songId)}`, data),
  deleteSong: (libId: string, songId: string) => request<void>('DELETE', `${lib(libId)}/songs/${enc(songId)}`),

  attachments: (libId: string, songId: string) =>
    request<Attachment[]>('GET', `${lib(libId)}/songs/${enc(songId)}/attachments`),
  uploadAttachment: (libId: string, songId: string, file: File, label = '') => {
    const form = new FormData()
    form.append('file', file, file.name)
    form.append('label', label)
    return request<Attachment>('POST', `${lib(libId)}/songs/${enc(songId)}/attachments`, form)
  },
  updateAttachment: (libId: string, id: string, data: { label?: string; sort_order?: number }) =>
    request<Attachment>('PATCH', `${lib(libId)}/attachments/${enc(id)}`, data),
  reorderAttachments: (libId: string, songId: string, ids: string[]) =>
    request<Attachment[]>('PUT', `${lib(libId)}/songs/${enc(songId)}/attachments/order`, { ids }),
  deleteAttachment: (libId: string, id: string) => request<void>('DELETE', `${lib(libId)}/attachments/${enc(id)}`),
  /** Address of the file itself, for an <audio> player or the PDF viewer (the login cookie goes along). */
  attachmentUrl: (libId: string, id: string) => `${lib(libId)}/attachments/${enc(id)}/content`,

  sets: (libId: string) => request<SetSummary[]>('GET', `${lib(libId)}/sets`),
  set: (libId: string, setId: string) => request<SongSetData>('GET', `${lib(libId)}/sets/${enc(setId)}`),
  saveSet: (libId: string, name: string, date: string, items: { song_id: string; key: string }[]) =>
    request<SongSetData>('POST', `${lib(libId)}/sets`, { name, date, items }),
  deleteSet: (libId: string, setId: string) => request<void>('DELETE', `${lib(libId)}/sets/${enc(setId)}`),

  exportSong: (libId: string, songId: string, format: ExportFormat, key: string, mode: ViewMode) =>
    download(
      'GET',
      `${lib(libId)}/songs/${enc(songId)}/export?format=${format}&key=${enc(key)}&mode=${mode}&${chordQuery()}`,
    ),
  export: (libId: string, req: ExportRequest) =>
    download('POST', `${lib(libId)}/export`, { ...chordOptions(), ...req }),
  exportText: async (libId: string, req: ExportRequest) =>
    (await download('POST', `${lib(libId)}/export`, { ...chordOptions(), ...req })).blob.text(),

  importFiles: (libId: string, files: File[], commit: boolean, decisions: Record<string, string> = {}) => {
    const form = new FormData()
    for (const f of files) form.append('files', f, (f as File & { webkitRelativePath?: string }).webkitRelativePath || f.name)
    form.append('commit', String(commit))
    form.append('decisions', JSON.stringify(decisions))
    return request<ImportPreview | ImportResult>('POST', `${lib(libId)}/import`, form)
  },

  /** Edits made to the storage folder's song and set files, saved as if made in the app. */
  folderChanges: (libId: string, changes: FolderChangesIn) =>
    request<FolderChangesOut>('POST', `${lib(libId)}/folder/changes`, changes),

  convert: (text: string, to: 'opensong' | 'chordpro') =>
    request<{ text: string }>('POST', '/api/convert', { text, to }).then((r) => r.text),

  /** Read a lyrics/chord sheet, ChordPro or OpenSong file into editor fields (nothing is saved). */
  parseSong: (file: File) => {
    const form = new FormData()
    form.append('file', file, file.name)
    return request<Omit<SongInput, 'chordpro'>>('POST', '/api/parse-song', form)
  },

  settings: () => request<LocalSettings>('GET', '/api/settings'),
  updateSettings: (data: Partial<LocalSettings>) => request<LocalSettings>('PATCH', '/api/settings', data),

  syncConnect: (url: string, email: string, password: string) =>
    request<{ user: AppInfo['user'] }>('POST', '/api/sync/connect', { url, email, password }),
  syncRemoteLibraries: () => request<LibraryInfo[]>('GET', '/api/sync/remote-libraries'),
  syncLink: (libId: string, remoteLibraryId: string) =>
    request('POST', `/api/sync/${enc(libId)}/link`, { remote_library_id: remoteLibraryId }),
  syncPreview: (libId: string) => request<SyncPreview>('POST', `/api/sync/${enc(libId)}/preview`),
  syncApply: (libId: string, resolutions: Record<string, string>, direction = 'both') =>
    request<Record<string, number>>('POST', `/api/sync/${enc(libId)}/apply`, { resolutions, direction }),
}

export interface FolderChangesIn {
  songs: { file: string; text: string; id?: string }[]
  sets: { file: string; text: string; id?: string }[]
  delete_songs: string[]
  delete_sets: string[]
}

export interface FolderChangesOut {
  saved: { file: string; kind: 'song' | 'set'; id: string }[]
  deleted: number
  errors: { file: string; error: string }[]
}

export interface ImportPreview {
  items: {
    source: string
    kind: 'song' | 'set'
    format: 'opensong' | 'chordpro' | 'text'
    title: string
    existing_id: string | null
    error: string
  }[]
}

export type ImportResult = Record<'songs' | 'sets' | 'skipped' | 'errors', number>

export interface LocalLibrary {
  id: string
  name: string
  kind: 'folder' | 'sqlite'
  path: string
  set_song_path: string
  remote_url: string
  remote_library_id: string
  last_sync: string
}

export interface LocalSettings {
  online_url: string
  display_mode: 'light' | 'dark'
  theme: Theme
  default_view: ViewMode
  libraries: LocalLibrary[]
  active_library: string
  remote_token: boolean
}

export interface SyncPreview {
  summary: Record<'push' | 'pull' | 'conflict' | 'same', number>
  entries: {
    key: string
    kind: 'song' | 'set' | 'attachment'
    title: string
    action: 'push' | 'pull' | 'conflict'
    local_modified: string
    remote_modified: string
  }[]
}

export function saveBlob(file: DownloadedFile): void {
  const url = URL.createObjectURL(file.blob)
  const a = document.createElement('a')
  a.href = url
  a.download = file.filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
}

/** Print an HTML document via a hidden iframe (v1 printHTML). */
export function printHtml(html: string): void {
  const frame = document.createElement('iframe')
  frame.style.cssText = 'position:fixed;right:0;bottom:0;width:0;height:0;border:0;'
  document.body.appendChild(frame)
  frame.addEventListener('load', () => {
    const win = frame.contentWindow!
    const go = () => {
      win.focus()
      win.print()
      setTimeout(() => frame.remove(), 60_000)
    }
    // The viewer sets __REDLARK_READY__ after rendering.
    const wait = (n: number) =>
      (win as unknown as { __REDLARK_READY__?: boolean }).__REDLARK_READY__ || n <= 0 ? go() : setTimeout(() => wait(n - 1), 50)
    wait(60)
  })
  frame.srcdoc = html
}
