/**
 * Lineup management: points scored against max PF (the best lineup a
 * roster allowed that week, bench included, IR not). The numbers come from
 * the backend (app/lineups.py); these helpers pick and word them.
 */
import type { LineupPlayer, LineupSummary, LineupTeam, LineupWeek, SeasonLineups } from '../api'

/** Which games a total covers: the regular season, or championship-bracket
 * playoff games. Consolation games count in neither. */
export type LineupPhase = 'regular' | 'playoffs'

export function summaryFor(
  x: { regular_season: LineupSummary; playoffs: LineupSummary },
  phase: LineupPhase,
): LineupSummary {
  return phase === 'playoffs' ? x.playoffs : x.regular_season
}

/** 0.9234 → "92.3%". */
export function formatPct(efficiency: number): string {
  return `${(efficiency * 100).toFixed(1)}%`
}

/** "Justin Jefferson (WR) 24.3" */
export function playerLabel(p: LineupPlayer): string {
  return `${p.name} (${p.position}) ${p.points.toFixed(1)}`
}

/** A team's place in the league by efficiency, among teams with games in
 * that phase: { rank: 3, of: 12 }. Ties share the higher place. */
export function efficiencyRank(
  season: SeasonLineups,
  teamId: number,
  phase: LineupPhase,
): { rank: number; of: number } | null {
  const ranked = season.teams.filter((t) => summaryFor(t, phase).games > 0)
  const mine = ranked.find((t) => t.team_id === teamId)
  if (!mine) return null
  const eff = summaryFor(mine, phase).efficiency
  return { rank: 1 + ranked.filter((t) => summaryFor(t, phase).efficiency > eff).length, of: ranked.length }
}

export type TeamWeek = LineupWeek & { team: LineupTeam }

/** The season's worst lineup weeks, most points left on the bench first:
 * regular-season and playoff games (not consolation) that missed anything. */
export function worstWeeks(season: SeasonLineups, phase: LineupPhase, limit = 10): TeamWeek[] {
  const kind = phase === 'playoffs' ? 'playoff' : 'regular'
  return season.teams
    .flatMap((team) => team.weeks.filter((w) => w.kind === kind && w.missed_points > 0).map((w) => ({ ...w, team })))
    .sort((a, b) => b.missed_points - a.missed_points || a.week - b.week)
    .slice(0, limit)
}

/** Efficiency as a colour class: green at 95%+, red under 85%. */
export function efficiencyTone(efficiency: number): 'good' | 'ok' | 'bad' {
  if (efficiency >= 0.95) return 'good'
  if (efficiency >= 0.85) return 'ok'
  return 'bad'
}
