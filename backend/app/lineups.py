"""Lineup management: each team's points against its max PF, the most it
could have scored that week with the best lineup its roster allowed.

Built from the weekly box scores (2019 on), which list every rostered
player, bench included, with the points he scored. The best lineup fills the
league's starting slots (`settings.position_slot_counts`) from the team's
starters and bench, each player in a slot his position is eligible for.
Players on IR are left out: they couldn't have been started without a move.

Pure functions; the loader (`loaders._compute_lineups_for_year`) feeds them
cached box scores and caches the result.
"""

from __future__ import annotations

# Positions each lineup slot takes (espn_api's slot names). A slot not
# listed takes only its own position.
SLOT_ELIGIBLE: dict[str, frozenset[str]] = {
    "QB": frozenset({"QB"}),
    "TQB": frozenset({"QB"}),
    "RB": frozenset({"RB"}),
    "WR": frozenset({"WR"}),
    "TE": frozenset({"TE"}),
    "RB/WR": frozenset({"RB", "WR"}),
    "WR/TE": frozenset({"WR", "TE"}),
    "RB/WR/TE": frozenset({"RB", "WR", "TE"}),
    "OP": frozenset({"QB", "RB", "WR", "TE"}),
    "K": frozenset({"K"}),
    "D/ST": frozenset({"D/ST"}),
    "DL": frozenset({"DT", "DE", "DL"}),
    "DB": frozenset({"CB", "S", "DB"}),
    "DP": frozenset({"DT", "DE", "DL", "LB", "CB", "S", "DB"}),
}

# Slots that aren't starting ones.
NON_STARTING = frozenset({"BE", "IR", "FA", ""})

# Scores closer than this are equal.
_EPS = 1e-6


def starting_slots(slot_counts: dict[str, int]) -> list[str]:
    """The league's starting slots, one entry per slot (["QB", "RB", "RB", ...])."""
    return [s for s, n in slot_counts.items() if s not in NON_STARTING for _ in range(int(n or 0))]


def _eligible(player: dict, slot: str) -> bool:
    if player.get("slot_position") == slot:
        return True  # where he actually played is always allowed
    return player.get("position", "") in SLOT_ELIGIBLE.get(slot, frozenset({slot}))


def _max_assignment(weights: list[list[float | None]]) -> list[int | None]:
    """Best assignment of rows (slots) to distinct columns (players).
    weights[i][j] is None where row i can't take column j. A row stays empty
    (None) only when no column it can take is left: a slot is filled whenever
    an eligible player is there, even one who scored below zero, as a manager
    would. Returns the column for each row.

    The Hungarian algorithm on a square cost matrix: the players, then one
    "empty" column per slot, priced so filling a slot always beats leaving it.
    """
    n = len(weights)
    if n == 0:
        return []
    m = len(weights[0]) if weights else 0
    size = m + n  # columns: players, then an empty seat per slot
    big = 1e9
    empty = 1e5
    # Minimise cost = -weight; rows padded to `size` with dummy rows of 0.
    cost = [[0.0] * size for _ in range(size)]
    for i in range(n):
        for j in range(m):
            w = weights[i][j]
            cost[i][j] = big if w is None else -w
        for j in range(m, size):
            cost[i][j] = empty
    # e-maxx Hungarian, 1-indexed.
    u = [0.0] * (size + 1)
    v = [0.0] * (size + 1)
    p = [0] * (size + 1)
    way = [0] * (size + 1)
    for i in range(1, size + 1):
        p[0] = i
        j0 = 0
        minv = [float("inf")] * (size + 1)
        used = [False] * (size + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = float("inf")
            j1 = 0
            for j in range(1, size + 1):
                if used[j]:
                    continue
                cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                if cur < minv[j]:
                    minv[j] = cur
                    way[j] = j0
                if minv[j] < delta:
                    delta = minv[j]
                    j1 = j
            for j in range(size + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    row_to_col: list[int | None] = [None] * n
    for j in range(1, size + 1):
        i = p[j]
        if 1 <= i <= n and j <= m and cost[i - 1][j - 1] < big:
            row_to_col[i - 1] = j - 1
    return row_to_col


def optimal_lineup(lineup: list[dict], slot_counts: dict[str, int]) -> tuple[float, list[dict]]:
    """The best lineup a team could have set from `lineup` (a box score side's
    players): its points, and each slot with the player in it (slot,
    player), starters as they'd be listed. IR players are left out.

    The league's slots come from `slot_counts`; a slot the team actually
    filled more often than that (a setting changed mid-season) is allowed as
    often as it was used, so the lineup that was set is always possible and
    max PF is never below the points scored.

    Among lineups worth the same, the one closest to what was set wins, so an
    equal swap isn't reported as a mistake.
    """
    players = [p for p in lineup if p.get("slot_position") != "IR"]
    slots = starting_slots(slot_counts)
    used: dict[str, int] = {}
    for p in players:
        s = p.get("slot_position", "")
        if s not in NON_STARTING:
            used[s] = used.get(s, 0) + 1
    for s, n in used.items():
        slots.extend([s] * max(0, n - slots.count(s)))
    # Tiny bonuses break ties toward the lineup that was set: a starter keeps
    # his place over an equal bench player, and his own slot over another.
    weights: list[list[float | None]] = []
    for slot in slots:
        row: list[float | None] = []
        for p in players:
            if not _eligible(p, slot):
                row.append(None)
                continue
            bonus = 0.0
            if p.get("slot_position") not in NON_STARTING:
                bonus += 2e-4
                if p.get("slot_position") == slot:
                    bonus += 1e-4
            row.append(float(p.get("points") or 0.0) + bonus)
        weights.append(row)
    picks = _max_assignment(weights)
    chosen = [(slot, players[j]) for slot, j in zip(slots, picks) if j is not None]
    total = round(sum(float(p.get("points") or 0.0) for _, p in chosen), 2)
    return total, [{"slot": s, "player": p} for s, p in chosen]


def _player_brief(p: dict) -> dict:
    return {
        "player_id": p.get("player_id"),
        "name": p.get("name", ""),
        "position": p.get("position", ""),
        "slot": p.get("slot_position", ""),
        "points": round(float(p.get("points") or 0.0), 2),
    }


def team_week(side: dict, opponent: dict | None, slot_counts: dict[str, int]) -> dict:
    """One team's week: points scored, max PF, and the lineup decisions that
    separate them (who should have started, who should have sat)."""
    lineup = side.get("lineup") or []
    starters = [p for p in lineup if p.get("slot_position") not in NON_STARTING]
    actual = round(sum(float(p.get("points") or 0.0) for p in starters), 2)
    best, picks = optimal_lineup(lineup, slot_counts)
    best = max(best, actual)
    best_ids = {id(x["player"]) for x in picks}
    started_ids = {id(p) for p in starters}
    should_start = sorted(
        (
            {**_player_brief(x["player"]), "optimal_slot": x["slot"]}
            for x in picks
            if id(x["player"]) not in started_ids
        ),
        key=lambda b: -b["points"],
    )
    should_sit = sorted(
        (_player_brief(p) for p in starters if id(p) not in best_ids),
        key=lambda b: b["points"],
    )
    bench = [p for p in lineup if p.get("slot_position") == "BE"]
    row = {
        "team_id": side["team_id"],
        "actual_points": actual,
        "optimal_points": round(best, 2),
        "missed_points": round(best - actual, 2),
        "efficiency": round(actual / best, 4) if best > 0 else 1.0,
        "bench_points": round(sum(float(p.get("points") or 0.0) for p in bench), 2),
        "should_have_started": should_start,
        "should_have_sat": should_sit,
        "opponent_team_id": None,
        "opponent_points": None,
        "result": None,
        "optimal_would_win": False,
    }
    if opponent:
        opp = round(sum(
            float(p.get("points") or 0.0)
            for p in opponent.get("lineup") or []
            if p.get("slot_position") not in NON_STARTING
        ), 2)
        diff = actual - opp
        result = "T" if abs(diff) < _EPS else ("W" if diff > 0 else "L")
        row.update({
            "opponent_team_id": opponent["team_id"],
            "opponent_points": opp,
            "result": result,
            # A game the best lineup would have won (a loss or a tie).
            "optimal_would_win": result != "W" and best - opp > _EPS,
        })
    return row


def week_rows(box_scores: dict, slot_counts: dict[str, int]) -> list[dict]:
    """Every team that played a game in one week's box scores. Byes (no
    opponent) aren't games and are left out."""
    rows = []
    for m in box_scores.get("matchups", []):
        home, away = m.get("home"), m.get("away")
        if not home or not away:
            continue
        rows.append(team_week(home, away, slot_counts))
        rows.append(team_week(away, home, slot_counts))
    return rows


def summarize(weeks: list[dict]) -> dict:
    """Totals over a team's weeks: points against max PF, the share of it
    scored (efficiency), perfect weeks, and games the best lineup would have
    won."""
    actual = sum(w["actual_points"] for w in weeks)
    best = sum(w["optimal_points"] for w in weeks)
    n = len(weeks)
    return {
        "games": n,
        "actual_points": round(actual, 2),
        "optimal_points": round(best, 2),
        "missed_points": round(best - actual, 2),
        "missed_per_game": round((best - actual) / n, 2) if n else 0.0,
        "efficiency": round(actual / best, 4) if best > 0 else (1.0 if n else 0.0),
        "perfect_weeks": sum(1 for w in weeks if w["missed_points"] < 0.005),
        "losses_to_lineup": sum(1 for w in weeks if w["optimal_would_win"]),
    }


def combine(summaries: list[dict]) -> dict:
    """Several summaries (an owner's seasons) as one."""
    games = sum(s["games"] for s in summaries)
    actual = sum(s["actual_points"] for s in summaries)
    best = sum(s["optimal_points"] for s in summaries)
    return {
        "games": games,
        "actual_points": round(actual, 2),
        "optimal_points": round(best, 2),
        "missed_points": round(best - actual, 2),
        "missed_per_game": round((best - actual) / games, 2) if games else 0.0,
        "efficiency": round(actual / best, 4) if best > 0 else (1.0 if games else 0.0),
        "perfect_weeks": sum(s["perfect_weeks"] for s in summaries),
        "losses_to_lineup": sum(s["losses_to_lineup"] for s in summaries),
    }


def aggregate_seasons(seasons: list[dict], worst_limit: int = 10) -> tuple[list[dict], list[dict]]:
    """Season payloads (oldest first) summed per owner, most efficient first,
    and the league's worst weeks: the most points left on the bench in a
    regular-season or playoff game."""
    by_owner: dict[str, dict] = {}
    worst: list[dict] = []
    for season in seasons:
        for team in season["teams"]:
            oid = team["owner_id"]
            if not oid:
                continue
            agg = by_owner.setdefault(oid, {"regular": [], "playoffs": [], "seasons": 0})
            # The latest season's names and logo win (seasons come oldest first).
            agg.update(
                owner_id=oid,
                owner_name=team["owner_name"],
                current_team_name=team["team_name"],
                current_logo_url=team.get("logo_url", ""),
            )
            agg["seasons"] += 1
            agg["regular"].append(team["regular_season"])
            agg["playoffs"].append(team["playoffs"])
            for w in team["weeks"]:
                if w["kind"] != "consolation" and w["missed_points"] > 0:
                    worst.append({
                        **w,
                        "year": season["year"],
                        "owner_id": oid,
                        "owner_name": team["owner_name"],
                        "team_name": team["team_name"],
                    })
    owners = [
        {
            "owner_id": a["owner_id"],
            "owner_name": a["owner_name"],
            "current_team_name": a["current_team_name"],
            "current_logo_url": a["current_logo_url"],
            "seasons_with_data": a["seasons"],
            "regular_season": combine(a["regular"]),
            "playoffs": combine(a["playoffs"]),
        }
        for a in by_owner.values()
    ]
    owners.sort(key=lambda o: o["regular_season"]["efficiency"], reverse=True)
    worst.sort(key=lambda w: w["missed_points"], reverse=True)
    return owners, worst[:worst_limit]
