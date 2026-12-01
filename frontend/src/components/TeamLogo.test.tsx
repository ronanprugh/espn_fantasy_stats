import { fireEvent, render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { TeamLogo } from './TeamLogo'

describe('TeamLogo', () => {
  it('shows the image, hidden from screen readers, without a referrer', () => {
    const { container } = render(<TeamLogo src="https://example.com/a.png" name="Gridiron Gang" />)
    const img = container.querySelector('img')!
    expect(img.getAttribute('src')).toBe('https://example.com/a.png')
    expect(img.getAttribute('alt')).toBe('')
    expect(img.getAttribute('referrerpolicy')).toBe('no-referrer')
  })

  it("falls back to the team's initials when there's no logo or it won't load", () => {
    const none = render(<TeamLogo src="" name="Gridiron Gang" size={40} />)
    expect(none.container.textContent).toBe('GG')

    const bad = render(<TeamLogo src="https://example.com/missing.png" name="Touchdown Town" size={40} />)
    fireEvent.error(bad.container.querySelector('img')!)
    expect(bad.container.querySelector('img')).toBeNull()
    expect(bad.container.textContent).toBe('TT')
  })

  it('shows one initial at small sizes', () => {
    const { container } = render(<TeamLogo src="" name="Gridiron Gang" size={20} />)
    expect(container.textContent).toBe('G')
  })

  it('holds the space, empty, while the logo is unknown', () => {
    const { container } = render(<TeamLogo src={undefined} name="Gridiron Gang" />)
    expect(container.querySelector('.team-logo.pending')).not.toBeNull()
    expect(container.textContent).toBe('')
  })
})
