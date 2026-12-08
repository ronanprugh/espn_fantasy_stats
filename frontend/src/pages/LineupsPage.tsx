/**
 * Lineups: how well each team set its lineup, as points scored against max
 * PF (the most the roster could have scored that week, bench included, IR
 * not), for a season or summed across every season since 2019 (box scores
 * start then). Below the table, the worst lineup weeks: the most points left
 * on the bench. `?year=` (or `all`) and `?phase=playoffs`.
 *
 * A team's week by week is on its Team Hub, Lineups tab.
 */
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  fetchLineupsAggregate,
  fetchLineupsForYear,
  type LeagueLineupsAggregate,
  type LineupSummary,
  type SeasonLineups,
} from '../api'
import { EfficiencyBar } from '../components/EfficiencyBar'
import { ErrorMessage } from '../components/ErrorMessage'
import { LineupCalls } from '../components/LineupCalls'
import { TableSkeleton } from '../components/Loading'
import { NoLeagueSelected } from '../components/NoLeagueSelected'
import { SeasonPicker } from '../components/SeasonPicker'
import { SortableTh, type SortDir } from '../components/SortableTh'
import { TeamLink } from '../components/TeamLink'
import { TeamLogo } from '../components/TeamLogo'
import { useFromHere } from '../hooks/useFromHere'
import { useLeagueYears } from '../hooks/useLeagueYears'
import { useUrlState } from '../hooks/useUrlState'
import { isYours, useYourTeam } from '../hooks/useYourTeam'
import { boxScoreHref } from '../lib/links'
import { summaryFor, worstWeeks, type LineupPhase } from '../lib/lineups'
import { loadSeasons } from '../lib/loadSeasons'

type YearMode = number | 'all'

type Row = {
  ownerId: string
  teamName: string
  ownerName: string
  logoUrl: string
  seasons?: number
} & LineupSummary

type SortKey =
  | 'teamName'
  | 'efficiency'
  | 'actual_points'
  | 'optimal_points'
  | 'missed_points'
  | 'missed_per_game'
  | 'perfect_weeks'
  | 'losses_to_lineup'
  | 'seasons'

/** A week in the worst-weeks list, whichever view it came from. */
type BadWeek = {
  key: string
  year: number
  week: number
  ownerId: string
  teamName: string
  ownerName: string
  teamId: number
  opponentId: number | null | undefined
  actual: number
  optimal: number
  missed: number
  result: string | null | undefined
  wouldWin: boolean
  calls: Parameters<typeof LineupCalls>[0]['week']
}

export function LineupsPage() {
  const { leagueId, years } = useLeagueYears()
  const yourTeam = useYourTeam()
  const fromHere = useFromHere('Lineups')
  const [params, update] = useUrlState()
  const yearParam = params.get('year')
  const phase: LineupPhase = params.get('phase') === 'playoffs' ? 'playoffs' : 'regular'
  const [season, setSeason] = useState<SeasonLineups | null>(null)
  const [agg, setAgg] = useState<LeagueLineupsAggregate | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [progress, setProgress] = useState<[number, number] | null>(null)
  const [sortKey, setSortKey] = useState<SortKey>('efficiency')
  const [sortDir, setSortDir] = useState<SortDir>('desc')

  const eligibleYears = useMemo(() => years.filter((y) => y >= 2019), [years])
  const urlYear = yearParam === 'all' ? 'all' : yearParam && /^\d{4}$/.test(yearParam) ? Number(yearParam) : null
  const yearMode: YearMode | null =
    urlYear ?? (eligibleYears.length > 0 ? eligibleYears[eligibleYears.length - 1] : null)

  const eligibleKey = eligibleYears.join(',')
  useEffect(() => {
    if (!leagueId || yearMode === null) return
    if (yearMode === 'all' && eligibleYears.length === 0) return
    let cancelled = false
    setLoading(true)
    setError(null)
    setProgress(null)
    const fail = (e: Error) => !cancelled && setError(e.message)
    const done = () => !cancelled && setLoading(false)
    if (yearMode === 'all') {
      // Each season first, so the aggregate is answered from the server's
      // cache (as on Positional Stats).
      loadSeasons(
        eligibleYears,
        (y) => fetchLineupsForYear(leagueId, y),
        (n, total) => !cancelled && setProgress([n, total]),
      )
        .then(() => fetchLineupsAggregate(leagueId))
        .then((d) => {
          if (cancelled) return
          setAgg(d)
          setSeason(null)
        })
        .catch(fail)
        .finally(done)
    } else {
      fetchLineupsForYear(leagueId, yearMode)
        .then((d) => {
          if (cancelled) return
          setSeason(d)
          setAgg(null)
        })
        .catch(fail)
        .finally(done)
    }
    return () => {
      cancelled = true
    }
    // `eligibleKey` stands for `eligibleYears`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [leagueId, yearMode, eligibleKey])

  if (!leagueId) return <NoLeagueSelected />

  if (eligibleYears.length === 0) {
    return (
      <div className="page">
        <header className="page-header">
          <h2>Lineups</h2>
        </header>
        <p className="subtitle" style={{ marginTop: 24 }}>
          Lineups need box-score data (available from 2019 onward). This league has no eligible seasons yet.
        </p>
      </div>
    )
  }

  const isAll = yearMode === 'all'
  let rows: Row[] = []
  let bad: BadWeek[] = []
  if (isAll && agg) {
    rows = agg.owners.map((o) => ({
      ownerId: o.owner_id,
      teamName: o.current_team_name,
      ownerName: o.owner_name,
      logoUrl: o.current_logo_url ?? '',
      seasons: o.seasons_with_data,
      ...summaryFor(o, phase),
    }))
    const kind = phase === 'playoffs' ? 'playoff' : 'regular'
    bad = agg.worst_weeks
      .filter((w) => w.kind === kind)
      .map((w) => ({
        key: `${w.year}-${w.week}-${w.team_id}`,
        year: w.year,
        week: w.week,
        ownerId: w.owner_id,
        teamName: w.team_name,
        ownerName: w.owner_name,
        teamId: w.team_id,
        opponentId: w.opponent_team_id,
        actual: w.actual_points,
        optimal: w.optimal_points,
        missed: w.missed_points,
        result: w.result,
        wouldWin: w.optimal_would_win,
        calls: w,
      }))
  } else if (season) {
    rows = season.teams.map((t) => ({
      ownerId: t.owner_id,
      teamName: t.team_name,
      ownerName: t.owner_name,
      logoUrl: t.logo_url ?? '',
      ...summaryFor(t, phase),
    }))
    bad = worstWeeks(season, phase).map((w) => ({
      key: `${season.year}-${w.week}-${w.team_id}`,
      year: season.year,
      week: w.week,
      ownerId: w.team.owner_id,
      teamName: w.team.team_name,
      ownerName: w.team.owner_name,
      teamId: w.team_id,
      opponentId: w.opponent_team_id,
      actual: w.actual_points,
      optimal: w.optimal_points,
      missed: w.missed_points,
      result: w.result,
      wouldWin: w.optimal_would_win,
      calls: w,
    }))
  }
  rows = rows.filter((r) => r.games > 0)

  const sorted = [...rows].sort((a, b) => {
    const va = sortKey === 'teamName' ? a.teamName : sortKey === 'seasons' ? (a.seasons ?? 0) : a[sortKey]
    const vb = sortKey === 'teamName' ? b.teamName : sortKey === 'seasons' ? (b.seasons ?? 0) : b[sortKey]
    const cmp = typeof va === 'number' && typeof vb === 'number' ? va - vb : String(va).localeCompare(String(vb))
    return sortDir === 'asc' ? cmp : -cmp
  })
  const handleSort = (key: SortKey) => {
    if (key === sortKey) setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'))
    else {
      setSortKey(key)
      // Names A→Z; points missed, least first; everything else most first.
      setSortDir(key === 'teamName' || key === 'missed_points' || key === 'missed_per_game' ? 'asc' : 'desc')
    }
  }

  const missing: [number, number[]][] = isAll
    ? Object.entries(agg?.missing_weeks ?? {}).map(([y, ws]) => [Number(y), ws])
    : season?.missing_weeks?.length
      ? [[season.year, season.missing_weeks]]
      : []
  const missingNote = missing.length
    ? `ESPN didn't return ${missing
        .map(([y, ws]) => `week${ws.length === 1 ? '' : 's'} ${ws.join(', ')} of ${y}`)
        .join('; ')}, so those games are left out for now. They're filled in on a later visit.`
    : null

  const slots = season
    ? Object.entries(season.slot_counts)
        .map(([s, n]) => (n > 1 ? `${n} ${s}` : s))
        .join(', ')
    : null

  return (
    <div className="page">
      <header className="page-header">
        <h2>Lineups</h2>
      </header>
      <p className="subtitle">
        Points scored against <strong>max PF</strong>: the most each team could have scored with the best lineup its
        roster allowed that week (bench included, IR not).
        {slots && <> Starting slots: {slots}.</>}
      </p>

      <SeasonPicker
        years={eligibleYears}
        value={yearMode}
        onChange={(m) => update({ year: String(m) })}
        leading={[{ value: 'all' as const, label: 'All Time' }]}
      />

      <nav className="hub-tabs" aria-label="Games">
        {(
          [
            ['regular', 'Regular Season'],
            ['playoffs', 'Playoffs'],
          ] as const
        ).map(([p, label]) => (
          <button
            key={p}
            className={p === phase ? 'active' : ''}
            aria-pressed={p === phase}
            onClick={() => update({ phase: p === 'regular' ? null : p })}
          >
            {label}
          </button>
        ))}
      </nav>

      {error && <ErrorMessage message={error} />}
      {loading && progress && progress[1] > 1 && (
        <p className="subtitle">
          Loading season {Math.min(progress[0] + 1, progress[1])} of {progress[1]}…
        </p>
      )}
      {loading && <TableSkeleton rows={10} cols={8} />}
      {!loading && missingNote && <p className="subtitle">{missingNote}</p>}

      {!loading && !error && (season || agg) && rows.length === 0 && (
        <p className="subtitle" style={{ marginTop: 16 }}>
          No {phase === 'playoffs' ? 'playoff' : 'regular-season'} games in this view yet.
        </p>
      )}

      {!loading && rows.length > 0 && (
        <div className="teams-wrap">
          <table className="teams lineups-table">
            <thead>
              <tr>
                <th className="num">#</th>
                <SortableTh sortKey="teamName" activeKey={sortKey} dir={sortDir} onClick={handleSort}>
                  {isAll ? 'Owner / Team' : 'Team'}
                </SortableTh>
                {isAll && (
                  <SortableTh sortKey="seasons" activeKey={sortKey} dir={sortDir} onClick={handleSort} numeric
                    title="Seasons with box-score data">
                    Sns
                  </SortableTh>
                )}
                <SortableTh sortKey="efficiency" activeKey={sortKey} dir={sortDir} onClick={handleSort} numeric
                  title="Points scored as a share of max PF">
                  Efficiency
                </SortableTh>
                <SortableTh sortKey="actual_points" activeKey={sortKey} dir={sortDir} onClick={handleSort} numeric
                  title="Points scored">
                  PF
                </SortableTh>
                <SortableTh sortKey="optimal_points" activeKey={sortKey} dir={sortDir} onClick={handleSort} numeric
                  title="The most the best lineup each week would have scored">
                  Max PF
                </SortableTh>
                <SortableTh sortKey="missed_points" activeKey={sortKey} dir={sortDir} onClick={handleSort} numeric
                  title="Max PF less points scored: points left on the bench">
                  Left on Bench
                </SortableTh>
                <SortableTh sortKey="missed_per_game" activeKey={sortKey} dir={sortDir} onClick={handleSort} numeric
                  title="Points left on the bench per game">
                  Per Game
                </SortableTh>
                <SortableTh sortKey="perfect_weeks" activeKey={sortKey} dir={sortDir} onClick={handleSort} numeric
                  title="Weeks the best lineup was the one set">
                  Perfect
                </SortableTh>
                <SortableTh sortKey="losses_to_lineup" activeKey={sortKey} dir={sortDir} onClick={handleSort} numeric
                  title="Games lost (or tied) that the best lineup would have won">
                  Lineup Ls
                </SortableTh>
              </tr>
            </thead>
            <tbody>
              {sorted.map((r, i) => (
                <tr key={r.ownerId || r.teamName} className={isYours(yourTeam, r.ownerId) ? 'your-team' : undefined}>
                  <td className="num">{i + 1}</td>
                  <td>
                    <div className="lineups-team">
                      <TeamLogo src={r.logoUrl} name={r.teamName} size={24} />
                      <div>
                        <TeamLink ownerId={r.ownerId} year={isAll ? null : (yearMode as number)} tab="lineups">
                          {r.teamName}
                        </TeamLink>
                        <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{r.ownerName}</div>
                      </div>
                    </div>
                  </td>
                  {isAll && <td className="num">{r.seasons}</td>}
                  <td className="num">
                    <EfficiencyBar efficiency={r.efficiency} />
                  </td>
                  <td className="num">{r.actual_points.toFixed(1)}</td>
                  <td className="num">{r.optimal_points.toFixed(1)}</td>
                  <td className="num">{r.missed_points.toFixed(1)}</td>
                  <td className="num">{r.missed_per_game.toFixed(1)}</td>
                  <td className="num">
                    {r.perfect_weeks}
                    <span className="lineups-of">/{r.games}</span>
                  </td>
                  <td className="num">{r.losses_to_lineup}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {!loading && bad.length > 0 && (
        <section className="lineups-worst">
          <h3>{isAll ? 'Most Points Left on the Bench, All Time' : 'Most Points Left on the Bench'}</h3>
          <ol className="lineups-worst-list">
            {bad.map((w) => {
              const body = (
                <>
                  <div className="lineups-worst-head">
                    <span className="lineups-worst-missed">−{w.missed.toFixed(1)}</span>
                    <span>
                      <strong>{w.teamName}</strong> <span className="lineups-of">{w.ownerName}</span>
                    </span>
                    <span className="lineups-of">
                      {isAll ? `${w.year} · ` : ''}Week {w.week} · {w.actual.toFixed(1)} of {w.optimal.toFixed(1)}
                      {w.result && <> · {w.result}</>}
                      {w.wouldWin && <> · best lineup would have won</>}
                    </span>
                  </div>
                  <LineupCalls week={w.calls} />
                </>
              )
              return (
                <li key={w.key} className={isYours(yourTeam, w.ownerId) ? 'your-team' : undefined}>
                  {w.opponentId != null ? (
                    <Link
                      to={boxScoreHref(w.year, w.week, w.teamId, w.opponentId)}
                      state={fromHere}
                      className="lineups-worst-link"
                      title="View box score"
                    >
                      {body}
                    </Link>
                  ) : (
                    body
                  )}
                </li>
              )
            })}
          </ol>
        </section>
      )}
    </div>
  )
}
