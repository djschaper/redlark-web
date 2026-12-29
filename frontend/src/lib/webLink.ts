// Links built from song data (a song's YouTube link) go into an href only when they're an ordinary
// web address. Anything else, like javascript: or data:, would run in the page when tapped.

export function webLink(url: string | null | undefined): string {
  const u = (url ?? '').trim()
  return /^https?:\/\/[^\s"'<>]+$/i.test(u) ? u : ''
}
