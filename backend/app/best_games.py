"""The best games of a season, and of all time, by how exciting they were.

A great game is high-scoring and close. Each played game in a season is
ranked twice against that season's other games:

- its total-points percentile (the highest-scoring game is 1, the lowest 0),
- its closeness percentile (the narrowest margin is 1, the widest 0),

and its excitement is the geometric mean of the two, out of 100. The
geometric mean means a game has to do well on both: a 2-point game that
both teams scored 80 in can't rank near the top, and neither can a shootout
won by 50.

Ranking within the season, rather than by raw points, lets games from
different seasons share one all-time list: a league's scoring rules, size
and era all change what a big score is.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

from .season_state import is_decided

DEFAULT_LIMIT = 10


def percentiles(values: list[float]) -> list[float]:
    """Each value's percentile rank among `values`, from 0 (the lowest) to 1
    (the highest). Equal values share the average of the ranks they span.
    A lone value is 1."""
    n = len(values)
    if n == 1:
        return [1.0]
    ordered = sorted(values)
    out = []
    for v in values:
        # Ranks 0..n-1; equal values take the midpoint of theirs.
        below = _count_below(ordered, v)
        equal = _count_below(ordered, v, inclusive=True) - below
        out.append((below + (equal - 1) / 2) / (n - 1))
    return out


def _count_below(ordered: list[float], v: float, inclusive: bool = False) -> int:
    lo, hi = 0, len(ordered)
    while lo < hi:
        mid = (lo + hi) // 2
        if ordered[mid] < v or (inclusive and ordered[mid] == v):
            lo = mid + 1
        else:
            hi = mid
    return lo


def _side(team_id: int, score: float, teams_by_id: dict[int, dict]) -> dict:
    team = teams_by_id.get(team_id, {})
    owner = (team.get("owners") or [{}])[0]
    owner_name = f"{owner.get('first_name', '')} {owner.get('last_name', '')}".strip()
    return {
        "team_id": team_id,
        "team_name": team.get("team_name", ""),
        "logo_url": team.get("logo_url", ""),
        "owner_id": owner.get("id"),
        "owner_name": owner_name or "—",
        "score": score,
    }


def season_games(year: int, teams_payload: dict, matchups: list[dict]) -> list[dict]:
    """Every played game of one season with its excitement, best first.

    Unplayed games and games still being played are left out: a partial score
    isn't a result, and neither is a future week's 0–0.
    """
    played = [m for m in matchups if is_decided(m)]
    if not played:
        return []
    teams_by_id = {t["team_id"]: t for t in teams_payload["teams"]}
    totals = [m["team_a_score"] + m["team_b_score"] for m in played]
    margins = [abs(m["team_a_score"] - m["team_b_score"]) for m in played]
    total_pct = percentiles(totals)
    # Negated, so the narrowest margin ranks highest.
    close_pct = percentiles([-x for x in margins])

    games = []
    for m, total, margin, tp, cp in zip(played, totals, margins, total_pct, close_pct):
        a = (m["team_a_id"], m["team_a_score"])
        b = (m["team_b_id"], m["team_b_score"])
        # Winner first; in a tie, the order ESPN gave.
        winner, loser = (b, a) if m["winner_id"] == m["team_b_id"] else (a, b)
        games.append({
            "year": year,
            "week": m["week"],
            "is_playoff": m["is_playoff"],
            "round_label": m.get("round_label", "playoff" if m["is_playoff"] else "regular"),
            "is_tie": m["winner_id"] is None,
            "winner": _side(*winner, teams_by_id),
            "loser": _side(*loser, teams_by_id),
            "total": round(total, 2),
            "margin": round(margin, 2),
            "losers_score": round(min(m["team_a_score"], m["team_b_score"]), 2),
            "total_pct": round(tp * 100, 1),
            "close_pct": round(cp * 100, 1),
            "excitement": round(math.sqrt(tp * cp) * 100, 1),
        })
    return sorted(games, key=_rank_key)


def _rank_key(g: dict) -> tuple:
    # Ties on excitement go to the higher losing score (high-scoring and
    # close in raw points), then to the earlier game.
    return (-g["excitement"], -g["losers_score"], g["year"], g["week"])


def best_games(
    seasons: Iterable[tuple[int, dict, list[dict]]],
    limit: int = DEFAULT_LIMIT,
    all_time: bool = True,
) -> dict:
    """The top `limit` games of each season, from (year, season teams payload,
    matchups), and the top `limit` of them all when `all_time`."""
    per_season = []
    everything: list[dict] = []
    for year, teams_payload, matchups in seasons:
        games = season_games(year, teams_payload, matchups)
        per_season.append({"year": year, "games_played": len(games), "games": games[:limit]})
        everything.extend(games)
    return {
        "limit": limit,
        "seasons": per_season,
        "all_time": sorted(everything, key=_rank_key)[:limit] if all_time else None,
    }
