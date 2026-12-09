/**
 * Team Hub, Lineups: the season's lineup management for one team: points
 * against max PF in total, and week by week with the calls that cost points.
 * Each week opens its box score. `?games=perfect|losses` narrows the weeks to
 * the perfect lineups, or to the games the best lineup would have won.
 */
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { fetchLineupsForYear, type SeasonLineups } from '../../api'
import { EfficiencyBar } from '../../components/EfficiencyBar'
import { ErrorMessage } from '../../components/ErrorMessage'
import { LineupCalls } from '../../components/LineupCalls'
import { RoundBadge } from '../../components/RoundBadge'
import { TableSkeleton } from '../../components/Loading'
import { boxScoreHref } from '../../lib/links'
import { useUrlState } from '../../hooks/useUrlState'
import { efficiencyRank, formatPct, matchesFilter, type LineupGameFilter } from '../../lib/lineups'
import { ordinal } from '../../lib/teamHub'
import { StatCard } from './SummaryTab'
import { type FromHere, type Opponent } from './shared'

export const FIRST_LINEUP_YEAR = 2019

export function LineupsTab({
  leagueId,
  year,
  teamId,
  opponent,
  fromHere,
}: {
  leagueId: number
  year: number
  teamId: number
  opponent: Opponent
  fromHere: FromHere
}) {
  const [season, setSeason] = useState<SeasonLineups | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [params, update] = useUrlState()
  const gamesParam = params.get('games')
  const filter: LineupGameFilter | null = gamesParam === 'perfect' || gamesParam === 'losses' ? gamesParam : null

  useEffect(() => {
    let cancelled = false
    setSeason(null)
    setError(null)
    fetchLineupsForYear(leagueId, year)
      .then((s) => !cancelled && setSeason(s))
      .catch((e: Error) => !cancelled && setError(e.message))
    return () => {
      cancelled = true
    }
  }, [leagueId, year])

  if (error) return <ErrorMessage message={error} />
  if (!season || season.year !== year) return <TableSkeleton rows={8} cols={6} />

  const team = season.teams.find((t) => t.team_id === teamId)
  if (!team || team.weeks.length === 0) {
    return <p className="subtitle">No completed games with box scores this season yet.</p>
  }
  const reg = team.regular_season
  const po = team.playoffs
  const rank = efficiencyRank(season, teamId, 'regular')
  const shown = filter ? team.weeks.filter((w) => matchesFilter(w, filter)) : team.weeks
  const filters: [LineupGameFilter | null, string, number][] = [
    [null, 'All games', team.weeks.length],
    ['perfect', 'Perfect lineups', team.weeks.filter((w) => matchesFilter(w, 'perfect')).length],
    ['losses', 'Lineup losses', team.weeks.filter((w) => matchesFilter(w, 'losses')).length],
  ]
  const teamName = (id: number | null | undefined) => season.teams.find((t) => t.team_id === id)?.team_name ?? '—'

  return (
    <section className="hub-lineups">
      <h3>Lineups — {year}</h3>
      <p className="subtitle">
        Points scored against max PF: the best lineup the roster allowed each week (bench included, IR not).
      </p>
      {reg.games > 0 && (
        <section className="hub-summary">
          <StatCard
            label="Lineup Efficiency"
            value={formatPct(reg.efficiency)}
            sub={rank ? `${ordinal(rank.rank)} of ${rank.of} · regular season` : 'regular season'}
          />
          <StatCard
            label="Left on Bench"
            value={reg.missed_points.toFixed(1)}
            sub={`${reg.missed_per_game.toFixed(1)} per game · ${reg.actual_points.toFixed(1)} of ${reg.optimal_points.toFixed(1)}`}
          />
          <StatCard label="Perfect Lineups" value={String(reg.perfect_weeks)} sub={`of ${reg.games} regular-season games`} />
          <StatCard
            label="Lineup Losses"
            value={String(reg.losses_to_lineup)}
            sub="regular-season games the best lineup would have won"
          />
          {po.games > 0 && (
            <StatCard
              label="Playoff Efficiency"
              value={formatPct(po.efficiency)}
              sub={`${po.missed_points.toFixed(1)} left on bench in ${po.games} game${po.games === 1 ? '' : 's'}`}
            />
          )}
        </section>
      )}

      <div className="lineups-filters" role="group" aria-label="Show games">
        {filters.map(([f, label, n]) => (
          <button
            key={label}
            type="button"
            className={f === filter ? 'active' : ''}
            aria-pressed={f === filter}
            onClick={() => update({ games: f })}
          >
            {label} <span className="lineups-filter-count">{n}</span>
          </button>
        ))}
      </div>

      {shown.length === 0 && (
        <p className="subtitle">
          {filter === 'perfect' ? 'No perfect lineups this season yet.' : 'No games the best lineup would have won.'}
        </p>
      )}

      <div className="teams-wrap" hidden={shown.length === 0}>
        <table className="teams lineups-weeks">
          <thead>
            <tr>
              <th className="num">Wk</th>
              <th>Opponent</th>
              <th>Result</th>
              <th className="num">PF</th>
              <th className="num">Max PF</th>
              <th className="num">Efficiency</th>
              <th>Lineup calls</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((w) => {
              const won = w.result === 'W'
              const lost = w.result === 'L'
              return (
                <tr key={w.week} className={w.opponent_team_id != null ? 'clickable-row link-row' : undefined}>
                  <td className="num">
                    {w.opponent_team_id != null && (
                      <Link
                        to={boxScoreHref(year, w.week, teamId, w.opponent_team_id)}
                        state={fromHere}
                        className="row-cover"
                        title="View box score"
                        aria-label={`Box score: week ${w.week}`}
                      />
                    )}
                    {w.week}
                  </td>
                  <td>
                    {w.kind !== 'regular' && (
                      <>
                        <RoundBadge round={w.kind === 'playoff' ? 'playoff' : 'consolation'} />{' '}
                      </>
                    )}
                    {opponent(year, w.opponent_team_id ?? null, teamName(w.opponent_team_id))}
                  </td>
                  <td>
                    {w.result && (
                      <span className={`result-tag ${won ? 'won' : lost ? 'lost' : ''}`}>{w.result}</span>
                    )}
                    {w.optimal_would_win && (
                      <span className="lineups-flip" title="The best lineup would have won">
                        {' '}
                        → W
                      </span>
                    )}
                  </td>
                  <td className="num">{w.actual_points.toFixed(1)}</td>
                  <td className="num">{w.optimal_points.toFixed(1)}</td>
                  <td className="num">
                    <EfficiencyBar efficiency={w.efficiency} />
                  </td>
                  <td>
                    <LineupCalls week={w} />
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}
