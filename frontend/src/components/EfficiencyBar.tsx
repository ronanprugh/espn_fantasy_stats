import { efficiencyTone, formatPct } from '../lib/lineups'

/** Efficiency as a number and a short bar, coloured by how good it is. */
export function EfficiencyBar({ efficiency }: { efficiency: number }) {
  // The bar spans 70–100%, where nearly every team-season falls, so the
  // differences show.
  const width = Math.max(0, Math.min(1, (efficiency - 0.7) / 0.3)) * 100
  return (
    <span className={`eff eff-${efficiencyTone(efficiency)}`}>
      <span className="eff-bar" aria-hidden="true">
        <span style={{ width: `${width}%` }} />
      </span>
      {formatPct(efficiency)}
    </span>
  )
}
