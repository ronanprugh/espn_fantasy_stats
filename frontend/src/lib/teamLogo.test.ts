import { describe, expect, it } from 'vitest'
import { logoSrc, monogram } from './teamLogo'

describe('logoSrc', () => {
  it('keeps https and upgrades http', () => {
    expect(logoSrc('https://g.espncdn.com/lm-static/logo.png')).toBe('https://g.espncdn.com/lm-static/logo.png')
    expect(logoSrc('http://i.imgur.com/abc.jpg')).toBe('https://i.imgur.com/abc.jpg')
  })

  it("loads a logo uploaded to ESPN through the backend, for the league", () => {
    const espn = 'https://mystique-api.fantasy.espn.com/apis/v1/domains/lm/images/abc123'
    expect(logoSrc(espn, 77)).toBe(
      `/espn-fantasy-stats/api/leagues/77/logo?url=${encodeURIComponent(espn)}`,
    )
    // With no league to ask for, there's nothing that would load.
    expect(logoSrc(espn)).toBeNull()
  })

  it('drops anything that is not a web image', () => {
    expect(logoSrc('')).toBeNull()
    expect(logoSrc(undefined)).toBeNull()
    expect(logoSrc('javascript:alert(1)')).toBeNull()
    expect(logoSrc('data:image/svg+xml,<svg/>')).toBeNull()
    expect(logoSrc('not a url')).toBeNull()
  })
})

describe('monogram', () => {
  it('takes the initials of the first two words', () => {
    expect(monogram('Walter Payton Bowl')).toBe('WP')
    expect(monogram('the  Replacements')).toBe('TR')
  })

  it('takes one letter from a one-word name, skipping leading punctuation', () => {
    expect(monogram('Juggernauts')).toBe('J')
    expect(monogram('"Dynasty"')).toBe('D')
  })

  it('never comes back empty', () => {
    expect(monogram('🏈')).toBe('🏈')
    expect(monogram('')).toBe('?')
  })
})
