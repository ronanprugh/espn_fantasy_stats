import { useEffect, useMemo, useState } from 'react'
import {
  fetchAggregate,
  fetchAllSeasons,
  fetchBestGames,
  type AllSeasons,
  type BestGames,
  type LeagueAggregate,
} from '../api'
import { AggregateTable } from '../components/AggregateTable'
import { BEST_GAMES_EXPLAINER, BestGamesList } from '../components/BestGames'
import { ErrorMessage } from '../components/ErrorMessage'
import { TableSkeleton } from '../components/Loading'
import { NoLeagueSelected } from '../components/NoLeagueSelected'
import { SeasonHistoryTable } from '../components/SeasonHistoryTable'
import { useCloseGames } from '../hooks/useCloseGames'
import { useLeagueYears } from '../hooks/useLeagueYears'
import { usePowerRankings } from '../hooks/usePowerRankings'
import { useUrlState } from '../hooks/useUrlState'
import { ownerSeasonStats, ownerStats } from '../lib/powerRankings'
import { isInProgress } from '../lib/seasonStats'

type Tab = 'all' | 'seasons' | 'games'

/** League history: each owner's career totals, or every team-season ranked. */
export function AllTimePage() {
  const { leagueId, leagueName } = useLeagueYears()
  // ?view=seasons for Every Season, ?view=games for Best Games; nothing for All Time.
  const [params, update] = useUrlState()
  const view = params.get('view')
  const tab: Tab = view === 'seasons' || view === 'games' ? view : 'all'
  const setTab = (t: Tab) => update({ view: t === 'all' ? null : t })
  // Every Season's advanced columns, kept in the URL (?more=1) like Standings.
  const showMore = params.get('more') === '1'

  const [aggregateData, setAggregateData] = useState<LeagueAggregate | null>(null)
  const [allSeasonsData, setAllSeasonsData] = useState<AllSeasons | null>(null)
  const [bestGames, setBestGames] = useState<BestGames | null>(null)
  const [showCurrent, setShowCurrent] = useState(true)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const closeGames = useCloseGames(leagueId, tab === 'seasons')
  // Power rank columns, when the league has rankings. Never waited on: the
  // columns appear once it lands.
  const pr = usePowerRankings(leagueId)
  const prByOwner = useMemo(
    () => (pr.hasData && pr.data ? new Map(ownerStats(pr.data).map((o) => [o.ownerId, o])) : undefined),
    [pr.data, pr.hasData],
  )
  const prBySeason = useMemo(
    () => (pr.hasData && pr.data ? ownerSeasonStats(pr.data) : undefined),
    [pr.data, pr.hasData],
  )

  useEffect(() => {
    if (!leagueId) return
    let cancelled = false
    setLoading(true)
    setError(null)
    const p =
      tab === 'all'
        ? fetchAggregate(leagueId).then((d) => !cancelled && setAggregateData(d))
        : tab === 'seasons'
          ? fetchAllSeasons(leagueId).then((d) => !cancelled && setAllSeasonsData(d))
          : fetchBestGames(leagueId).then((d) => !cancelled && setBestGames(d))
    p.catch((e: Error) => !cancelled && setError(e.message)).finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
  }, [leagueId, tab])

  if (!leagueId) return <NoLeagueSelected />

  const hasCurrent = allSeasonsData?.seasons.some(isInProgress) ?? false
  const shownSeasons =
    allSeasonsData?.seasons.filter((s) => showCurrent || !isInProgress(s)) ?? []

  return (
    <div className="page">
      <header className="page-header">
        <h2>All-Time</h2>
        {leagueName && <span className="league">{leagueName}</span>}
      </header>
      <nav className="years" aria-label="View">
        <button onClick={() => setTab('all')} className={tab === 'all' ? 'active' : ''}>
          All Time
        </button>
        <button onClick={() => setTab('seasons')} className={tab === 'seasons' ? 'active' : ''}>
          Every Season
        </button>
        <button onClick={() => setTab('games')} className={tab === 'games' ? 'active' : ''}>
          Best Games
        </button>
      </nav>
      {error && <ErrorMessage message={error} />}
      {loading && <TableSkeleton rows={10} cols={9} nameLines={1} toolbar />}
      {!loading && tab === 'games' && bestGames?.all_time && (
        <section className="best-games">
          <p className="subtitle">
            The {bestGames.all_time.length} most exciting games across{' '}
            {bestGames.seasons.length} seasons. {BEST_GAMES_EXPLAINER} Ranking within each season lets games
            from different scoring eras compete.
          </p>
          <BestGamesList games={bestGames.all_time} showYear fromLabel="Best Games" />
        </section>
      )}
      {!loading && tab === 'all' && aggregateData && (
        <>
          <p className="subtitle">
            {aggregateData.start_year}–{aggregateData.end_year} ·{' '}
            {aggregateData.years.length} seasons · {aggregateData.owners.length} owners
          </p>
          <AggregateTable owners={aggregateData.owners} powerRankings={prByOwner} />
        </>
      )}
      {!loading && tab === 'seasons' && allSeasonsData && (
        <>
          <div className="season-history-bar">
            <p className="subtitle">
              {shownSeasons.reduce((n, s) => n + s.teams.length, 0)} team-seasons across{' '}
              {shownSeasons.length} seasons · sorted by Avg PF — click any column to re-rank
            </p>
            <div className="season-toggles">
              {hasCurrent && (
                <label className="season-toggle">
                  <input
                    type="checkbox"
                    checked={showCurrent}
                    onChange={(e) => setShowCurrent(e.target.checked)}
                  />
                  Show current season
                </label>
              )}
              <label className="season-toggle">
                <input
                  type="checkbox"
                  checked={showMore}
                  onChange={(e) => update({ more: e.target.checked ? '1' : null })}
                />
                More stats
              </label>
            </div>
          </div>
          <SeasonHistoryTable
            seasons={shownSeasons}
            closeGames={closeGames}
            powerRankings={prBySeason}
            showMore={showMore}
          />
        </>
      )}
    </div>
  )
}
