import { useLayoutEffect, useRef } from 'react'

/**
 * For a `.teams-wrap.sticky` table with more than one pinned column: measures
 * the first two pinned header cells (th.sticky-1, th.sticky-2) and sets
 * --sticky-1-w and --sticky-2-w on the wrapper, so each pinned column starts
 * where the one before it ends (see styles.css). Measured rather than fixed:
 * a fixed width either wastes space or lets a header (with its sort arrow)
 * slide under the next pinned column, depending on the font.
 *
 * Returns the ref for the wrapper. `deps` are what changes which columns are
 * pinned.
 */
export function useStickyOffsets(deps: readonly unknown[] = []) {
  const wrapRef = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const wrap = wrapRef.current
    if (!wrap) return
    const cells = [1, 2]
      .map((n) => [n, wrap.querySelector<HTMLElement>(`th.sticky-${n}`)] as const)
      .filter((c): c is readonly [number, HTMLElement] => c[1] !== null)
    if (cells.length === 0) return
    const set = () => {
      for (const [n, cell] of cells) wrap.style.setProperty(`--sticky-${n}-w`, `${cell.offsetWidth}px`)
    }
    set()
    const ro = new ResizeObserver(set)
    for (const [, cell] of cells) ro.observe(cell)
    return () => ro.disconnect()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps)
  return wrapRef
}
