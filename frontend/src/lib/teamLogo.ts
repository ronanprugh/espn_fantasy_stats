/**
 * Team logos come from ESPN, which keeps whatever image URL the owner gave
 * it: its own uploads, or a link to anywhere on the web.
 */

/** The URL to load, or null when there's nothing safe to show. Only web
 * images: anything but http(s) is dropped, and http is asked for over https,
 * since the app is served over https (a host that can't answer falls back to
 * the monogram). */
export function logoSrc(url: string | null | undefined): string | null {
  if (!url) return null
  let u: URL
  try {
    u = new URL(url.trim())
  } catch {
    return null
  }
  if (u.protocol === 'http:') u.protocol = 'https:'
  return u.protocol === 'https:' ? u.href : null
}

/** One or two letters standing in for a team with no logo: the initials of
 * its first two words ("Walter Payton Bowl" → "WP"), or its first character. */
export function monogram(name: string): string {
  const words = name
    .split(/\s+/)
    .map((w) => w.replace(/^[^\p{L}\p{N}]+/u, ''))
    .filter(Boolean)
  const first = (w: string) => Array.from(w)[0] ?? ''
  if (words.length >= 2) return (first(words[0]) + first(words[1])).toUpperCase()
  if (words.length === 1) return first(words[0]).toUpperCase()
  return Array.from(name.trim())[0] ?? '?'
}
