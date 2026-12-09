import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { LineupSummary, LineupTeam, LineupWeek, SeasonLineups } from '../api'
import * as api from '../api'
import { LineupsPage } from './LineupsPage'

vi.mock('../hooks/useLeagueYears', () => ({
  useLeagueYears: () => ({ leagueId: 1, years: [2024], loading: false, error: null }),
}))
vi.mock('../hooks/useYourTeam', async (original) => ({
  ...(await original<typeof import('../hooks/useYourTeam')>()),
  useYourTeam: () => null,
}))
vi.mock('../api', async (original) => ({
  ...(await original<typeof import('../api')>()),
  fetchLineupsForYear: vi.fn(),
  fetchLineupsAggregate: vi.fn(),
}))
const fetchLineupsForYear = vi.mocked(api.fetchLineupsForYear)

const week = (n: number, actual: number, optimal: number, opp: number, opponent: number): LineupWeek => ({
  week: n,
  kind: 'regular',
  team_id: 1,
  actual_points: actual,
  optimal_points: optimal,
  missed_points: optimal - actual,
  efficiency: actual / optimal,
  bench_points: 0,
  should_have_started: [],
  should_have_sat: [],
  opponent_team_id: opponent,
  opponent_points: opp,
  result: actual > opp ? 'W' : 'L',
  optimal_would_win: actual < opp && optimal > opp,
})

const summary = (games: number, perfect: number, losses: number): LineupSummary => ({
  games,
  actual_points: 300,
  optimal_points: 330,
  missed_points: 30,
  missed_per_game: 10,
  efficiency: 0.91,
  perfect_weeks: perfect,
  losses_to_lineup: losses,
})

const team = (id: number, name: string, weeks: LineupWeek[], perfect: number, losses: number): LineupTeam => ({
  team_id: id,
  team_name: name,
  owner_id: `o${id}`,
  owner_name: `${name} Owner`,
  regular_season: summary(weeks.length, perfect, losses),
  playoffs: summary(0, 0, 0),
  weeks,
})

// Alpha: week 1 perfect (won), week 2 lost 90–100 with 110 on offer, week 3 lost 80–120.
const SEASON: SeasonLineups = {
  league_id: 1,
  year: 2024,
  reg_season_count: 14,
  slot_counts: { QB: 1 },
  teams: [
    team(1, 'Alpha', [week(1, 120, 120, 100, 2), week(2, 90, 110, 100, 2), week(3, 80, 100, 120, 2)], 1, 1),
    team(2, 'Bravo', [], 0, 0),
  ],
}
SEASON.teams[1].regular_season = summary(3, 0, 0)

function renderPage(search = '?year=2024') {
  return render(
    <MemoryRouter initialEntries={[`/lineups${search}`]}>
      <LineupsPage />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  fetchLineupsForYear.mockReset()
  fetchLineupsForYear.mockResolvedValue(SEASON)
})

describe('LineupsPage', () => {
  it('opens the games behind a lineup-losses count, each linking to its box score', async () => {
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: /Alpha's games the best lineup would have won/ }))
    const list = screen.getByText('Alpha: games the best lineup would have won').closest('.lineups-games') as HTMLElement
    const links = within(list).getAllByRole('link')
    expect(links).toHaveLength(1)
    expect(links[0].textContent).toContain('Wk 2')
    expect(links[0].getAttribute('href')).toBe('/box_score/2024/2/1/2')
  })

  it('opens the perfect lineups, and closes on a second click', async () => {
    renderPage()
    const count = await screen.findByRole('button', { name: /Alpha's perfect lineups/ })
    await userEvent.click(count)
    expect(count.getAttribute('aria-expanded')).toBe('true')
    const list = screen.getByText('Alpha: perfect lineups').closest('.lineups-games') as HTMLElement
    expect(within(list).getAllByRole('link').map((a) => a.textContent)).toEqual([expect.stringContaining('Wk 1')])
    await userEvent.click(count)
    expect(screen.queryByText('Alpha: perfect lineups')).toBeNull()
  })

  it('leaves a zero count as plain text', async () => {
    renderPage()
    await screen.findByRole('button', { name: /Alpha's perfect lineups/ })
    expect(screen.queryByRole('button', { name: /Bravo's/ })).toBeNull()
  })
})
