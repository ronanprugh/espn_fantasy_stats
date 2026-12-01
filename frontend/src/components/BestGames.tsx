/**
 * The most exciting games: high-scoring and close. Used for one season on
 * Standings and for the whole league on All-Time.
 *
 * Each game's excitement is the geometric mean of two percentile ranks within
 * its season: total points, and closeness (see backend app/best_games.py).
 */
import { Link } from 'react-router-dom'
import { type BestGame, type BestGameSide } from '../api'
import { useFromHere } from '../hooks/useFromHere'
import { boxScoreHref, noBoxScoreReason } from '../lib/links'
import { RoundBadge } from './RoundBadge'
import { TeamLink } from './TeamLink'
import { TeamLogo } from './TeamLogo'

export const BEST_GAMES_EXPLAINER =
  'Excitement ranks every game in its season twice, by total points and by how close it was, and takes the geometric mean, so a game has to be both high-scoring and close to rate near 100.'

function Side({ side, year, won }: { side: BestGameSide; year: number; won: boolean }) {
  return (
    <div className={`bg-side${won ? ' won' : ''}`}>
      <TeamLogo src={side.logo_url} name={side.team_name} size={22} />
      <span className="bg-names">
        <TeamLink ownerId={side.owner_id} year={year} className="bg-team">
          {side.team_name}
        </TeamLink>
        <span className="bg-owner">{side.owner_name}</span>
      </span>
      <span className="bg-score">{side.score.toFixed(2)}</span>
    </div>
  )
}

function GameCard({ g, rank, showYear, fromHere }: {
  g: BestGame
  rank: number
  showYear: boolean
  fromHere: ReturnType<typeof useFromHere>
}) {
  const unavailable = noBoxScoreReason(g.year)
  return (
    <li className={`bg-card${unavailable ? '' : ' clickable'}`} title={unavailable ?? undefined}>
      {!unavailable && (
        <Link
          to={boxScoreHref(g.year, g.week, g.winner.team_id, g.loser.team_id)}
          state={fromHere}
          className="card-cover"
          aria-label={`Box score: ${g.year} week ${g.week}, ${g.winner.team_name} ${g.winner.score.toFixed(2)} to ${g.loser.team_name} ${g.loser.score.toFixed(2)}`}
        />
      )}
      <div className="bg-rank" aria-hidden="true">{rank}</div>
      <div className="bg-body">
        <div className="bg-meta">
          <span>
            {showYear && `${g.year} · `}Week {g.week}
          </span>
          <RoundBadge round={g.round_label} hideRegular />
          {g.is_tie && <span className="round-badge">Tie</span>}
        </div>
        <Side side={g.winner} year={g.year} won={!g.is_tie} />
        <Side side={g.loser} year={g.year} won={false} />
        <div className="bg-stats">
          {g.total.toFixed(2)} total · {g.margin.toFixed(2)} margin
        </div>
      </div>
      <div
        className="bg-excitement"
        title={`Top ${Math.max(1, Math.round(100 - g.total_pct))}% for points, top ${Math.max(1, Math.round(100 - g.close_pct))}% for closeness that season`}
      >
        <span className="bg-excitement-value">{Math.round(g.excitement)}</span>
        <span className="bg-excitement-label">Excitement</span>
      </div>
    </li>
  )
}

export function BestGamesList({
  games,
  showYear = false,
  fromLabel,
}: {
  games: BestGame[]
  /** Name the season on each game, for lists that span seasons. */
  showYear?: boolean
  /** The Box Score back link's label. */
  fromLabel: string
}) {
  const fromHere = useFromHere(fromLabel)
  return (
    <ol className="bg-list">
      {games.map((g, i) => (
        <GameCard
          key={`${g.year}-${g.week}-${g.winner.team_id}-${g.loser.team_id}`}
          g={g}
          rank={i + 1}
          showYear={showYear}
          fromHere={fromHere}
        />
      ))}
    </ol>
  )
}
