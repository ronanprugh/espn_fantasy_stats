/**
 * Team logos come from ESPN, which keeps whatever image URL the owner gave
 * it: its own uploads, or a link to anywhere on the web.
 */
import { BASE_PATH } from '../base'

/** Where ESPN keeps logos uploaded to it. It won't serve them to a page on
 * another site, so they come through the backend (app/logos.py), which has
 * the league's ESPN cookies. */
const ESPN_IMAGE_HOST = 'mystique-api.fantasy.espn.com'

/** The URL to load, or null when there's nothing safe to show. Only web
 * images: anything but http(s) is dropped, and http is asked for over https,
 * since the app is served over https (a host that can't answer falls back to
 * the monogram). A logo uploaded to ESPN loads through the backend, for the
 * league it belongs to. */
export function logoSrc(url: string | null | undefined, leagueId?: number | null): string | null {
  if (!url) return null
  let u: URL
  try {
    u = new URL(url.trim())
  } catch {
    return null
  }
  if (u.protocol === 'http:') u.protocol = 'https:'
  if (u.protocol !== 'https:') return null
  if (u.hostname === ESPN_IMAGE_HOST) {
    return leagueId ? `${BASE_PATH}/api/leagues/${leagueId}/logo?${new URLSearchParams({ url: u.href })}` : null
  }
  return u.href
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
