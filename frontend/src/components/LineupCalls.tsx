/**
 * The lineup calls that cost points in a week: bench players who belonged in
 * the best lineup (+), and the starters they'd have replaced (−).
 */
import type { LineupWeek } from '../api'
import { playerLabel } from '../lib/lineups'

export function LineupCalls({ week, max = 3 }: { week: Pick<LineupWeek, 'should_have_started' | 'should_have_sat'>; max?: number }) {
  const start = week.should_have_started.slice(0, max)
  const sit = week.should_have_sat.slice(0, max)
  if (start.length === 0 && sit.length === 0) return <span className="lineup-perfect">Perfect lineup</span>
  return (
    <div className="lineup-calls">
      {start.length > 0 && (
        <div className="lineup-call start" title="On the bench, but in the best lineup">
          <span className="lineup-call-sign" aria-hidden="true">+</span>
          <span className="visually-hidden">Should have started: </span>
          {start.map(playerLabel).join(' · ')}
        </div>
      )}
      {sit.length > 0 && (
        <div className="lineup-call sit" title="Started, but not in the best lineup">
          <span className="lineup-call-sign" aria-hidden="true">−</span>
          <span className="visually-hidden">Should have sat: </span>
          {sit.map(playerLabel).join(' · ')}
        </div>
      )}
    </div>
  )
}
