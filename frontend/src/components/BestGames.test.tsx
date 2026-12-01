import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import type { BestGame } from '../api'
import { BestGamesList } from './BestGames'

const game = (over: Partial<BestGame> = {}): BestGame => ({
  year: 2023,
  week: 7,
  is_playoff: false,
  round_label: 'regular',
  is_tie: false,
  winner: { team_id: 1, team_name: 'Gridiron Gang', owner_id: 'o1', owner_name: 'Alex A', score: 152.4 },
  loser: { team_id: 2, team_name: 'Touchdown Town', owner_id: 'o2', owner_name: 'Sam B', score: 149.1 },
  total: 301.5,
  margin: 3.3,
  losers_score: 149.1,
  total_pct: 98.9,
  close_pct: 95.6,
  excitement: 97.2,
  ...over,
})

const renderList = (games: BestGame[], showYear = false) =>
  render(
    <MemoryRouter>
      <BestGamesList games={games} showYear={showYear} fromLabel="Standings" />
    </MemoryRouter>,
  )

describe('BestGamesList', () => {
  it('ranks the games, winner first, with their excitement', () => {
    const { container } = renderList([game(), game({ week: 9, excitement: 80 })])
    const cards = container.querySelectorAll('.bg-card')
    expect(cards).toHaveLength(2)
    expect(cards[0].querySelector('.bg-rank')!.textContent).toBe('1')
    expect(cards[0].querySelector('.bg-excitement-value')!.textContent).toBe('97')
    expect(cards[0].querySelector('.bg-side.won')!.textContent).toContain('Gridiron Gang')
    expect(cards[0].textContent).toContain('301.50 total · 3.30 margin')
  })

  it("opens the game's box score, and team names open Team Hub", () => {
    renderList([game()])
    expect(screen.getByLabelText(/^Box score: 2023 week 7/).getAttribute('href')).toBe('/box_score/2023/7/1/2')
    expect(screen.getByText('Gridiron Gang').closest('a')!.getAttribute('href')).toContain('team=o1')
  })

  it('has no box score link before 2019', () => {
    renderList([game({ year: 2016 })])
    expect(screen.queryByLabelText(/^Box score/)).toBeNull()
  })

  it('names the season only when asked, and marks playoff rounds and ties', () => {
    const { container, rerender } = renderList([game({ round_label: 'championship', is_playoff: true })])
    expect(container.querySelector('.bg-meta')!.textContent).toBe('Week 7Championship')
    rerender(
      <MemoryRouter>
        <BestGamesList games={[game({ is_tie: true })]} showYear fromLabel="Best Games" />
      </MemoryRouter>,
    )
    expect(container.querySelector('.bg-meta')!.textContent).toBe('2023 · Week 7Tie')
    expect(container.querySelector('.bg-side.won')).toBeNull()
  })
})
