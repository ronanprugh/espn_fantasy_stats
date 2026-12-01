import { useState, type CSSProperties } from 'react'
import { useSelectedLeagueId } from '../contexts/LeagueContext'
import { logoSrc, monogram } from '../lib/teamLogo'

// Logos that failed to load this visit, so a list of them doesn't flash a
// broken image on every render before falling back.
const broken = new Set<string>()

/**
 * A team's ESPN logo, in a circle as ESPN shows it. A team without one (or
 * whose image won't load) gets its initials instead, so names stay aligned.
 * `src` undefined means the logo isn't known yet: the space is held, empty.
 *
 * Decorative: the team's name is always beside it, so it's hidden from
 * screen readers. No referrer is sent, since the image can live on any host.
 */
export function TeamLogo({
  src,
  name,
  size = 24,
  className,
}: {
  src: string | null | undefined
  name: string
  size?: number
  className?: string
}) {
  const url = logoSrc(src, useSelectedLeagueId())
  const [failed, setFailed] = useState<string | null>(null)
  const cls = `team-logo${className ? ` ${className}` : ''}`
  // The size as a custom property (see .team-logo), so a stylesheet rule can
  // still resize one, say on a phone, without fighting an inline width.
  const box = { '--team-logo-size': `${size}px` } as CSSProperties

  if (src === undefined) return <span className={`${cls} pending`} style={box} aria-hidden="true" />
  if (!url || failed === url || broken.has(url)) {
    return (
      <span className={`${cls} monogram`} style={box} aria-hidden="true">
        {/* Two letters don't read below about 28px: one does. */}
        {size < 28 ? Array.from(monogram(name))[0] : monogram(name)}
      </span>
    )
  }
  return (
    <img
      className={cls}
      src={url}
      alt=""
      width={size}
      height={size}
      style={box}
      loading="lazy"
      decoding="async"
      referrerPolicy="no-referrer"
      onError={() => {
        broken.add(url)
        setFailed(url)
      }}
    />
  )
}
