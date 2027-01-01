export interface Segment {
  chord: string
  lyric: string
}

export interface SongLine {
  kind: 'music' | 'comment'
  segments: Segment[]
}

export interface SongSection {
  code: string
  kind: string
  label: string
  indented: boolean
  lines: SongLine[]
}

export interface Attachment {
  id: string
  song_id: string
  kind: 'audio' | 'pdf'
  filename: string
  label: string
  content_type: string
  size_bytes: number
  sha256: string
  sort_order: number
  created_at: string
  updated_at: string
}

export interface SongPayload {
  id: string
  uuid: string
  title: string
  author: string
  copyright: string
  ccli: string
  key: string
  original_key: string
  tempo: string
  time_sig: string
  capo: string
  notes: string
  link_youtube: string
  tags: string[]
  youtube_url: string
  last_modified: string
  lyrics: string
  key_options: string[]
  sections: SongSection[]
  lyrics_sections: SongSection[]
  /** Audio and PDF files on the song (the app's song API; not in exported documents). */
  attachments?: Attachment[]
}

export interface SongSummary {
  id: string
  title: string
  author: string
  key: string
  uuid: string
  tags: string[]
  last_set: string | null
  recency: number
}

/** A tag in use in a library and how many songs have it. */
export interface TagCount {
  name: string
  count: number
}

export interface SetSummary {
  id: string
  name: string
  date?: string // YYYY-MM-DD, '' for an old set with none (missing from an older server)
  last_modified: string
}

export interface SetItem {
  song_id: string | null
  name: string
  key: string
  type: string
}

export interface SongSetData {
  id: string
  name: string
  date?: string
  last_modified: string
  items: SetItem[]
}

export interface LibraryInfo {
  id: string
  name: string
  role: 'viewer' | 'editor' | 'owner'
  kind: 'sql' | 'folder' | 'sqlite'
  path: string
  /** Hosted app: the organization the library belongs to. */
  org_id?: string
  org_name?: string
  /** Hosted app: the organization's home for sets made with "All libraries" picked, once used. */
  shared_sets_id?: string
}

/** A library just copied into another organization (POST /api/libraries/{id}/copy). */
export interface LibraryCopied {
  id: string
  name: string
  org_id: string
  org_name: string
  songs: number
  sets: number
  files: number
  /** Files listed on a song whose bytes weren't on the server, so they were left out. */
  missing_files: number
}

export type OrgRole = 'member' | 'admin' | 'owner'

export interface Org {
  id: string
  name: string
  role: OrgRole
  member?: boolean
  /** How many accounts are in it. */
  member_count?: number
  /** Only when it's just been made: its first library. */
  library_id?: string
  /** Song file space used across the organization's libraries, and its cap (null: no cap). */
  storage_used_bytes?: number
  storage_limit_bytes?: number | null
}

export interface OrgMember {
  id: string
  email: string
  name: string
  role: OrgRole
}

/** Someone who can be on a team or a set: an org member with an account, or a name-only person. */
export interface Person {
  id: string
  name: string
  user_id: string | null
  email: string
}

export interface Team {
  id: string
  name: string
  people: Person[]
}

export interface Roster {
  team_id: string | null
  team_name: string
  people: Person[]
}

/** An account as the admin page lists it. */
export interface AdminUser {
  id: string
  email: string
  name: string
  is_admin: boolean
  disabled: boolean
  created_at: string | null
  last_sign_in: string | null
  libraries: number
  orgs: { id: string; name: string; role: OrgRole }[]
}

/** An organization as the admin page lists it, with what's in it. */
/** An address Redlark no longer emails, from SES bounce and complaint reports (Admin page). */
export interface BlockedEmail {
  email: string
  reason: 'bounce' | 'complaint'
  detail: string
  created_at: string | null
}

export interface AdminOrg {
  id: string
  name: string
  created_at: string | null
  members: OrgMember[]
  libraries: { id: string; name: string }[]
  songs: number
  sets: number
  storage_bytes: number
}

/** What deleting an account would do (see admin.plan_delete on the server). */
export interface DeletePlan {
  delete_orgs: { id: string; name: string }[]
  leave_orgs: { id: string; name: string }[]
  blocked_by: { id: string; name: string }[]
}

export interface User {
  id: string
  email: string
  name: string
  is_admin: boolean
}

export interface AppInfo {
  version: string
  mode: 'server' | 'local'
  user: User | null
  allow_signup: boolean
  /** The server sends email: new accounts confirm their address, and "Forgot password?" works. */
  email_enabled?: boolean
  display_mode?: 'light' | 'dark'
  theme?: Theme
  default_view?: 'chords' | 'lyrics'
  active_library?: string
}

export type FeedbackKind = 'bug' | 'idea' | 'question' | 'other'

/** A message sent with Send feedback, as site admins see it. */
export interface FeedbackItem {
  id: number
  kind: FeedbackKind
  message: string
  page: string
  app_version: string
  user_agent: string
  created_at: string
  resolved_at: string | null
  user: { id: string; name: string; email: string } | null
}

export type ViewMode = 'chords' | 'lyrics'
/** Song preview layout: standard text size (scrolls), or shrink to fit the whole song on screen. */
export type SongLayout = 'standard' | 'fit'
/** Song list rows: compact (title only) or with each song's tag chips. */
export type SongListMode = 'compact' | 'tags'
export type ExportFormat = 'opensong' | 'chordpro' | 'pdf' | 'html' | 'text'

/** Data embedded in standalone (exported / print) documents. */
export interface StandaloneData {
  title: string
  songs: SongPayload[]
  mode: ViewMode
  print: boolean
  dark: boolean
  /** Chords in the highlight colour (missing in documents exported before this setting). */
  highlight_chords?: boolean
  /** Chords in these colors (light, dark) instead of Redlark blue: Settings > Colors and Chord color. */
  chord_color?: string
  chord_color_dark?: string
}

/** Light/dark setting. 'system' follows the device. */
export type Theme = 'system' | 'light' | 'dark'
