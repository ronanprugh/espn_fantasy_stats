import { describe, expect, it } from 'vitest'
import type { LineupSummary, LineupTeam, LineupWeek, SeasonLineups } from '../api'
import {
  efficiencyRank,
  efficiencyTone,
  formatPct,
  isPerfect,
  ownerGames,
  playerLabel,
  summaryFor,
  worstWeeks,
} from './lineups'

function summary(efficiency: number, games = 2): LineupSummary {
  return {
    games,
    actual_points: 0,
    optimal_points: 0,
    missed_points: 0,
    missed_per_game: 0,
    efficiency,
    perfect_weeks: 0,
    losses_to_lineup: 0,
  }
}

function week(w: number, missed: number, kind: LineupWeek['kind'] = 'regular'): LineupWeek {
  return {
    week: w,
    kind,
    team_id: 0,
    actual_points: 100,
    optimal_points: 100 + missed,
    missed_points: missed,
    efficiency: 100 / (100 + missed),
    bench_points: 0,
    should_have_started: [],
    should_have_sat: [],
    optimal_would_win: false,
  }
}

function team(team_id: number, eff: number, weeks: LineupWeek[] = [], playoffGames = 0): LineupTeam {
  return {
    team_id,
    team_name: `Team ${team_id}`,
    owner_id: `o${team_id}`,
    owner_name: `Owner ${team_id}`,
    regular_season: summary(eff),
    playoffs: summary(eff, playoffGames),
    weeks,
  }
}

function season(teams: LineupTeam[]): SeasonLineups {
  return { league_id: 1, year: 2024, reg_season_count: 14, slot_counts: { QB: 1 }, teams }
}

describe('lineups', () => {
  it('formats efficiency and players', () => {
    expect(formatPct(0.92345)).toBe('92.3%')
    expect(formatPct(1)).toBe('100.0%')
    expect(playerLabel({ name: 'A. Player', position: 'WR', slot: 'BE', points: 24.26 })).toBe('A. Player (WR) 24.3')
  })

  it('picks the phase', () => {
    const t = team(1, 0.9)
    expect(summaryFor(t, 'regular')).toBe(t.regular_season)
    expect(summaryFor(t, 'playoffs')).toBe(t.playoffs)
  })

  it('ranks by efficiency, ties sharing a place, among teams with games', () => {
    const s = season([team(1, 0.9), team(2, 0.95), team(3, 0.9), team(4, 0.8)])
    expect(efficiencyRank(s, 2, 'regular')).toEqual({ rank: 1, of: 4 })
    expect(efficiencyRank(s, 3, 'regular')).toEqual({ rank: 2, of: 4 })
    expect(efficiencyRank(s, 4, 'regular')).toEqual({ rank: 4, of: 4 })
    // No playoff games: unranked.
    expect(efficiencyRank(s, 1, 'playoffs')).toBeNull()
  })

  it('lists the worst weeks of a phase, most missed first', () => {
    const s = season([
      team(1, 0.9, [week(1, 5), week(2, 0), week(15, 40, 'playoff')]),
      team(2, 0.9, [week(1, 12), week(15, 30, 'consolation')]),
    ])
    expect(worstWeeks(s, 'regular').map((w) => [w.team.team_id, w.week])).toEqual([[2, 1], [1, 1]])
    expect(worstWeeks(s, 'playoffs').map((w) => [w.team.team_id, w.missed_points])).toEqual([[1, 40]])
    expect(worstWeeks(s, 'regular', 1)).toHaveLength(1)
  })

  it('colours efficiency', () => {
    expect(efficiencyTone(0.97)).toBe('good')
    expect(efficiencyTone(0.9)).toBe('ok')
    expect(efficiencyTone(0.7)).toBe('bad')
  })
})

describe('ownerGames', () => {
  const w = (n: number, missed: number, wouldWin = false, kind: LineupWeek['kind'] = 'regular'): LineupWeek => ({
    ...week(n, missed, kind),
    opponent_team_id: 2,
    optimal_would_win: wouldWin,
  })
  const s2023 = { ...season([team(1, 0.9, [w(3, 0), w(1, 12, true)]), team(2, 0.9)]), year: 2023 }
  const s2024 = {
    ...season([team(1, 0.9, [w(2, 0.004), w(4, 5, true), w(15, 0, false, 'playoff')]), team(2, 0.9)]),
    year: 2024,
  }

  it('lists the perfect weeks, by season and week, with the opponent', () => {
    const games = ownerGames([s2024, s2023], 'o1', 'regular', 'perfect')
    expect(games.map((g) => [g.year, g.week])).toEqual([[2023, 3], [2024, 2]])
    expect(games[0].opponentName).toBe('Team 2')
    expect(games[0].teamId).toBe(1)
  })

  it('lists the games the best lineup would have won', () => {
    expect(ownerGames([s2023, s2024], 'o1', 'regular', 'losses').map((g) => [g.year, g.week])).toEqual([
      [2023, 1],
      [2024, 4],
    ])
  })

  it('keeps to the phase and the owner', () => {
    expect(ownerGames([s2024], 'o1', 'playoffs', 'perfect').map((g) => g.week)).toEqual([15])
    expect(ownerGames([s2024], 'o2', 'regular', 'perfect')).toEqual([])
  })

  it('agrees with the backend on a perfect week', () => {
    expect(isPerfect({ missed_points: 0.004 })).toBe(true)
    expect(isPerfect({ missed_points: 0.01 })).toBe(false)
  })
})
