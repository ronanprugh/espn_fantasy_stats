"""Everything that talks to ESPN, through the `espn_api` library.

- When live-season data goes stale: REFRESH_POINTS and `last_refresh_point`.
- Fetching: `get_league` (a per-process cache of espn_api League objects) and
  `discover_years` (which seasons a league has played).
- Serialising League objects into plain dicts that can be cached as JSON and
  returned by the API: `serialize_teams`, `serialize_all_matchups`,
  `serialize_scoreboard`, `serialize_box_scores`, `serialize_playoffs`,
  `serialize_roster`.
- Aggregations over those dicts: `aggregate_by_owner`, `build_owner_history`,
  `close_game_records`, `compute_positional_week_points`.

ESPN team ids are per season (a slot can change hands), so anything spanning
seasons groups by owner id instead. Box scores and league activity exist only
from 2019 on.
"""

from datetime import datetime, time as clock_time, timedelta, timezone
from zoneinfo import ZoneInfo

import requests
import espn_api.requests.espn_requests as _espn_requests
from espn_api.football import League
from .season_state import season_over

EASTERN = ZoneInfo("America/New_York")

# Weekly points, in Eastern time, at which data for the season in progress goes
# stale and is re-fetched from ESPN on its next request. (weekday, time), with
# Monday as 0. Nothing runs on a schedule: a point only marks cached data as
# old, so the first request after it re-fetches, and a point nobody visits
# after costs nothing. Finished seasons never change and are kept indefinitely.
#
# - Midnight every day: the end of Thursday, Sunday and Monday night games
#   (they finish around 11:30pm), plus the day's waivers, trades and injury
#   news.
# - Sunday 4:30pm and 8:15pm: after the early and late afternoon windows. The
#   4:30 point also follows a London morning game.
# - Monday 1am: a Monday doubleheader can run past midnight.
# - Tuesday 9am: ESPN has finished processing the week and applied the
#   weekend's stat corrections.
#
# This is a stats app, not live scoring: a game in progress shows its score
# as of the last point.
MONDAY, TUESDAY, SUNDAY = 0, 1, 6
REFRESH_POINTS: tuple[tuple[int, clock_time], ...] = (
    *((day, clock_time(0, 0)) for day in range(7)),
    (SUNDAY, clock_time(16, 30)),
    (SUNDAY, clock_time(20, 15)),
    (MONDAY, clock_time(1, 0)),
    (TUESDAY, clock_time(9, 0)),
)

# (League, UTC time it was fetched). A League object is a snapshot taken at
# construction, so for the live season it has to go stale at the same refresh
# points as the DB cache — otherwise an expired DB row is just rebuilt from the
# same stale snapshot, for as long as the process lives.
_leagues: dict[tuple[int, int], tuple[League, datetime]] = {}
# league id -> (its seasons, UTC time they were discovered). Rediscovered
# after each refresh point, so a season ESPN starts serving shows up without
# a restart.
_years_cache: dict[int, tuple[list[int], datetime]] = {}


# How long any ESPN request may take: (connect, read) seconds. espn_api
# sends every request without a timeout, so one that ESPN accepts and never
# answers would hold a worker thread for good; this gives each a limit.
ESPN_TIMEOUT = (10, 30)


class _RequestsWithTimeout:
    """The `requests` module as espn_api sees it, with ESPN_TIMEOUT as the
    default for every call. Everything else passes through unchanged."""

    def __init__(self, module):
        self._module = module

    def get(self, *args, **kwargs):
        kwargs.setdefault("timeout", ESPN_TIMEOUT)
        return self._module.get(*args, **kwargs)

    def post(self, *args, **kwargs):
        kwargs.setdefault("timeout", ESPN_TIMEOUT)
        return self._module.post(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._module, name)


# espn_api makes all its requests through this module's `requests` name.
_espn_requests.requests = _RequestsWithTimeout(requests)

ESPN_GAMES = "https://lm-api-reads.fantasy.espn.com/apis/v3/games/ffl"
# The earliest season probed when checking access: a league that hasn't been
# renewed lately only answers for the seasons it played.
FIRST_PROBE_SEASON = 2015


class ESPNUnavailable(RuntimeError):
    """ESPN didn't give an answer we can use: a server error, or no season
    found for a league. Distinct from a bug on our side."""


class LeagueAccess:
    OK = "ok"
    DENIED = "denied"        # private, and these cookies can't read it
    NOT_FOUND = "not_found"  # no such league in recent seasons


def check_league_access(league_id: int, espn_s2: str | None, swid: str | None) -> str:
    """Whether ESPN lets these cookies (or none, for a public league) read the
    league. Asked of ESPN directly, never of the caches, which are shared by
    league id: that's what this check guards.

    Tries the season endpoint and the league-history endpoint, newest season
    first, back to FIRST_PROBE_SEASON. ESPN refusing access ends the search:
    the league exists and is private. Raises requests.RequestException, or
    ESPNUnavailable for an ESPN server error, when the answer can't be had;
    callers mustn't take that as access.
    """
    cookies = {"espn_s2": espn_s2, "SWID": swid} if espn_s2 and swid else None
    for year in range(current_season_year(), FIRST_PROBE_SEASON - 1, -1):
        for url, params in (
            (f"{ESPN_GAMES}/seasons/{year}/segments/0/leagues/{league_id}", {"view": "mSettings"}),
            (f"{ESPN_GAMES}/leagueHistory/{league_id}", {"seasonId": year, "view": "mSettings"}),
        ):
            r = requests.get(url, params=params, cookies=cookies, timeout=ESPN_TIMEOUT)
            if r.status_code == 200 and r.json():
                return LeagueAccess.OK
            if r.status_code in (401, 403):
                return LeagueAccess.DENIED
            if r.status_code >= 500:
                raise ESPNUnavailable(f"ESPN returned HTTP {r.status_code}")
    return LeagueAccess.NOT_FOUND


class WeekNotPlayedError(ValueError):
    """Raised for a week of the live season that ESPN hasn't reached yet.

    espn_api doesn't refuse these: it silently clamps any week past
    `current_week` to `current_week`, so asking for week 6 during week 5
    returns week 5's box scores labelled as week 6.
    """


def current_season_year(now: datetime | None = None) -> int:
    """The fantasy season in progress, or most recently finished.

    Seasons start in August or September and their playoffs run into early
    January, so January through July still belong to the previous year's season.
    """
    now = now or datetime.now()
    return now.year if now.month >= 8 else now.year - 1


def is_live_season(year: int) -> bool:
    """Whether `year` is the season in progress (or the most recent one), whose
    data can still change and so goes stale at each refresh point."""
    return year >= current_season_year()


def last_refresh_point(now: datetime | None = None) -> datetime:
    """The most recent point in REFRESH_POINTS at or before `now`.

    Live-season data fetched before this is stale. Computed on Eastern wall
    clock dates, so 9am stays 9am across daylight-saving changes.
    """
    now = (now or datetime.now(timezone.utc)).astimezone(EASTERN)
    points = []
    for weekday, at in REFRESH_POINTS:
        day = now.date() - timedelta(days=(now.weekday() - weekday) % 7)
        point = datetime.combine(day, at, tzinfo=EASTERN)
        if point > now:
            point = datetime.combine(day - timedelta(days=7), at, tzinfo=EASTERN)
        points.append(point)
    return max(points)


def get_league(
    league_id: int,
    year: int,
    espn_s2: str | None = None,
    swid: str | None = None,
) -> League:
    """The espn_api League for a season, cached per process.

    Constructing a League makes several ESPN requests, so it is reused until
    the season's data goes stale: never for a finished season, at the next
    refresh point for the live one. Pass the cookies for a private league.
    """
    key = (league_id, year)
    hit = _leagues.get(key)
    if hit is not None:
        league, fetched_at = hit
        if not (is_live_season(year) and fetched_at < last_refresh_point()):
            return league
    league = League(league_id=league_id, year=year, espn_s2=espn_s2, swid=swid)
    _leagues[key] = (league, datetime.now(timezone.utc))
    return league


def discover_years(
    league_id: int,
    espn_s2: str | None = None,
    swid: str | None = None,
    probe_window: int = 5,
) -> list[int]:
    """Return the sorted list of seasons this league has actually played.

    Probes backwards from the current calendar year to find a working
    season, reads `previousSeasons` from that fetch, and includes the
    probed year only if it has real game data (some seasons exist on
    ESPN before any games are played).

    Cached until the next refresh point (REFRESH_POINTS), like live-season
    data, so a season ESPN starts serving appears within a day.
    """
    hit = _years_cache.get(league_id)
    if hit is not None and hit[1] >= last_refresh_point():
        return hit[0]

    current = datetime.now().year
    last_err: Exception | None = None
    for candidate in range(current, current - probe_window, -1):
        try:
            lg = get_league(league_id, candidate, espn_s2=espn_s2, swid=swid)
        except Exception as e:
            last_err = e
            continue

        years = set(lg.previousSeasons)
        has_games = any((t.wins + t.losses + t.ties) > 0 for t in lg.teams)
        if has_games:
            years.add(candidate)

        if years:
            result = sorted(years)
            _years_cache[league_id] = (result, datetime.now(timezone.utc))
            return result

    raise ESPNUnavailable(
        f"Could not discover any seasons for league {league_id} in the last "
        f"{probe_window} years: {last_err}"
    )


def get_scoring_type(league: League) -> str:
    """Return 'ppr', 'half_ppr', or 'standard' based on reception points."""
    rec_item = next(
        (x for x in league.settings.scoring_format if x.get("id") == 53), None
    )
    if rec_item is None:
        return "standard"
    pts = rec_item.get("points", 0)
    if pts >= 1.0:
        return "ppr"
    if pts >= 0.5:
        return "half_ppr"
    return "standard"


def _playoff_record(team, reg_season_count: int, playoff_team_count: int) -> tuple[int, int]:
    """Single-elimination playoff record. Stops counting after first loss."""
    if team.standing > playoff_team_count:
        return (0, 0)
    wins = losses = 0
    for week_num, outcome in enumerate(team.outcomes):
        if week_num + 1 <= reg_season_count:
            continue
        if outcome == "W":
            wins += 1
        elif outcome == "L":
            losses += 1
            break
    return (wins, losses)


def aggregate_by_owner(seasons: list[dict]) -> list[dict]:
    """Combine per-season team payloads into per-owner totals.

    Keys on the primary owner's ID (stable across seasons), so an owner
    who renames their team still aggregates correctly.
    """
    agg: dict[str, dict] = {}
    for season in seasons:
        # Average finish counts finished seasons only; a season in progress
        # has standings, not finishes.
        finished = season_over(season)
        for team in season["teams"]:
            if not team["owners"]:
                continue
            owner = team["owners"][0]
            oid = owner["id"]
            if oid not in agg:
                agg[oid] = {
                    "owner_id": oid,
                    "owner_name": f"{owner['first_name']} {owner['last_name']}".strip(),
                    "team_names": [],
                    "_finishes": [],
                    "seasons_played": 0,
                    "wins": 0,
                    "losses": 0,
                    "ties": 0,
                    "playoff_wins": 0,
                    "playoff_losses": 0,
                    "points_for": 0.0,
                    "points_against": 0.0,
                }
            row = agg[oid]
            row["owner_name"] = f"{owner['first_name']} {owner['last_name']}".strip()
            # Seasons run oldest to newest, so the latest season's logo wins.
            row["logo_url"] = team.get("logo_url", "")
            name = team["team_name"]
            if name in row["team_names"]:
                row["team_names"].remove(name)
            row["team_names"].append(name)
            row["seasons_played"] += 1
            row["wins"] += team["wins"]
            row["losses"] += team["losses"]
            row["ties"] += team["ties"]
            row["playoff_wins"] += team["playoff_wins"]
            row["playoff_losses"] += team["playoff_losses"]
            row["points_for"] += team["points_for"]
            row["points_against"] += team["points_against"]
            if finished and team["final_standing"]:
                row["_finishes"].append(team["final_standing"])

    result = []
    for row in agg.values():
        games = row["wins"] + row["losses"] + row["ties"]
        avg_pf = row["points_for"] / games if games else 0.0
        avg_pa = row["points_against"] / games if games else 0.0
        finishes = row.pop("_finishes")
        row["team_names"].reverse()  # most-recent first
        result.append({
            **row,
            "points_for": round(row["points_for"], 2),
            "points_against": round(row["points_against"], 2),
            "avg_points_for": round(avg_pf, 2),
            "avg_points_against": round(avg_pa, 2),
            "avg_plus_minus": round(avg_pf - avg_pa, 2),
            "avg_finish": round(sum(finishes) / len(finishes), 2) if finishes else 0.0,
        })
    result.sort(key=lambda r: r["avg_finish"] or 999)
    return result


def build_owner_history(seasons: list[dict]) -> list[dict]:
    """Rearrange per-season team payloads into per-owner records.

    Each owner has a list of seasons in chronological order. owner_name and
    current_team_name reflect the owner's most recent season (since the
    incoming `seasons` list is ordered oldest → newest).
    """
    by_owner: dict[str, dict] = {}
    for season in seasons:
        # Same rule as the frontend's isInProgress: a season is current until
        # ESPN assigns every team a final standing, once its playoffs finish.
        in_progress = any(not t["final_standing"] for t in season["teams"])
        for team in season["teams"]:
            if not team["owners"]:
                continue
            owner = team["owners"][0]
            oid = owner["id"]
            if oid not in by_owner:
                by_owner[oid] = {
                    "owner_id": oid,
                    "owner_name": "",
                    "current_team_name": "",
                    "current_logo_url": "",
                    "seasons": [],
                }
            row = by_owner[oid]
            row["owner_name"] = f"{owner['first_name']} {owner['last_name']}".strip()
            row["current_team_name"] = team["team_name"]
            row["current_logo_url"] = team.get("logo_url", "")
            row["seasons"].append({
                "year": season["year"],
                "team_name": team["team_name"],
                "seed": team["standing"],
                "final_standing": team["final_standing"] or team["standing"],
                "wins": team["wins"],
                "losses": team["losses"],
                "ties": team["ties"],
                "playoff_wins": team["playoff_wins"],
                "playoff_losses": team["playoff_losses"],
                "points_for": team["points_for"],
                "points_against": team["points_against"],
                "avg_points_for": team["avg_points_for"],
                "avg_points_against": team["avg_points_against"],
                "avg_plus_minus": team["avg_plus_minus"],
                "in_progress": in_progress,
            })
    for row in by_owner.values():
        row["seasons"].sort(key=lambda s: s["year"])
    return sorted(by_owner.values(), key=lambda r: r["owner_name"].lower())


def _playoff_round_label(week: int, playoff_weeks: list[int]) -> str:
    """Position in the championship bracket — assumes last week is the final."""
    idx_from_end = len(playoff_weeks) - 1 - playoff_weeks.index(week)
    if idx_from_end == 0:
        return "championship"
    if idx_from_end == 1:
        return "semifinal"
    return "playoff"


def _build_alive_status(league: League) -> tuple[dict[int, dict[int, str]], list[int]]:
    """Map team_id → week → 'alive' or 'eliminated' (status ENTERING the week)."""
    s = league.settings
    reg_season = s.reg_season_count
    playoff_team_count = s.playoff_team_count

    playoff_weeks: set[int] = set()
    status: dict[int, dict[int, str]] = {}
    for t in league.teams:
        made_playoffs = t.standing <= playoff_team_count
        alive = made_playoffs
        per_week: dict[int, str] = {}
        for week_idx in range(reg_season, len(t.outcomes)):
            week = week_idx + 1
            playoff_weeks.add(week)
            per_week[week] = "alive" if alive else "eliminated"
            outcome = t.outcomes[week_idx]
            if alive and outcome == "L":
                alive = False
        status[t.team_id] = per_week
    return status, sorted(playoff_weeks)


def _matchup_round_label(
    week: int,
    team_a_id: int,
    team_b_id: int,
    reg_season: int,
    status: dict[int, dict[int, str]],
    playoff_weeks: list[int],
) -> str:
    if week <= reg_season:
        return "regular"
    a_alive = status.get(team_a_id, {}).get(week) == "alive"
    b_alive = status.get(team_b_id, {}).get(week) == "alive"
    # For byes (team plays itself), only their own status matters
    if team_a_id == team_b_id:
        return _playoff_round_label(week, playoff_weeks) if a_alive else "consolation"
    if a_alive and b_alive:
        return _playoff_round_label(week, playoff_weeks)
    return "consolation"


def serialize_all_matchups(league: League) -> list[dict]:
    """Return every matchup played in this season, deduped by week+pair."""
    s = league.settings
    reg_season = s.reg_season_count
    teams_by_id = {t.team_id: t for t in league.teams}
    status, playoff_weeks = _build_alive_status(league)
    matchups: list[dict] = []
    seen: set = set()
    for t in league.teams:
        for week_idx, opp in enumerate(t.schedule):
            week = week_idx + 1
            opp_id = opp.team_id if hasattr(opp, "team_id") else opp
            if opp_id == t.team_id:
                continue  # bye
            key = (week, frozenset([t.team_id, opp_id]))
            if key in seen:
                continue
            seen.add(key)
            opp_team = teams_by_id.get(opp_id)
            if not opp_team:
                continue
            outcome = t.outcomes[week_idx]
            if outcome == "W":
                winner_id = t.team_id
            elif outcome == "L":
                winner_id = opp_id
            else:
                winner_id = None
            matchups.append({
                "week": week,
                "is_playoff": week > reg_season,
                "round_label": _matchup_round_label(
                    week, t.team_id, opp_id, reg_season, status, playoff_weeks
                ),
                "team_a_id": t.team_id,
                "team_b_id": opp_id,
                "team_a_score": round(t.scores[week_idx], 2),
                "team_b_score": round(opp_team.scores[week_idx], 2),
                "winner_id": winner_id,
            })
    return matchups


CLOSE_GAME_MARGIN = 5.0


def close_game_records(
    matchups: list[dict], games_played: int, margin: float = CLOSE_GAME_MARGIN
) -> dict[int, dict]:
    """Regular-season record per team in games decided by fewer than `margin`.

    Stops at `games_played`: an unplayed or in-progress matchup has no
    winner_id, which is indistinguishable from a tie and would otherwise be
    counted as one. Teams with no close games are absent from the result.
    """
    records: dict[int, dict] = {}
    for m in matchups:
        if m["is_playoff"] or m["week"] > games_played:
            continue
        if abs(m["team_a_score"] - m["team_b_score"]) >= margin:
            continue
        for tid in (m["team_a_id"], m["team_b_id"]):
            rec = records.setdefault(tid, {"wins": 0, "losses": 0, "ties": 0})
            if m["winner_id"] is None:
                rec["ties"] += 1
            elif m["winner_id"] == tid:
                rec["wins"] += 1
            else:
                rec["losses"] += 1
    return records


POSITION_BUCKETS: dict[str, str] = {
    "QB": "QB",
    "RB": "RB",
    "WR": "WR",
    "TE": "TE",
    "K": "K",
    "D/ST": "D/ST",
    "RB/WR/TE": "FLEX",
    "WR/TE": "FLEX",
    "OP": "FLEX",
}
POSITIONS_ORDER = ["QB", "RB", "WR", "TE", "FLEX", "K", "D/ST"]


def compute_positional_week_points(
    box_scores_payload: dict,
) -> dict[int, dict[str, float]]:
    """Given the payload from box_scores endpoint, return team_id -> position -> total points.

    A player started in a FLEX slot contributes to BOTH the FLEX bucket AND
    their primary position bucket (so a WR played at FLEX boosts both WR and
    FLEX totals for that team).
    """
    out: dict[int, dict[str, float]] = {}
    for m in box_scores_payload.get("matchups", []):
        for side_key in ("home", "away"):
            side = m.get(side_key)
            if not side:
                continue
            team_id = side["team_id"]
            for p in side.get("lineup", []):
                slot = p.get("slot_position", "")
                bucket = POSITION_BUCKETS.get(slot)
                if not bucket:  # BE, IR, or unknown — skip
                    continue
                pts = float(p.get("points") or 0.0)
                team_buckets = out.setdefault(team_id, {})
                team_buckets[bucket] = team_buckets.get(bucket, 0.0) + pts
                # If the player was in a FLEX-type slot, also credit their
                # primary position (e.g. a WR in the FLEX slot counts toward
                # both FLEX and WR totals).
                if bucket == "FLEX":
                    primary = POSITION_BUCKETS.get(p.get("position", ""))
                    if primary and primary != "FLEX":
                        team_buckets[primary] = team_buckets.get(primary, 0.0) + pts
    return out


def serialize_roster(team) -> list[dict]:
    """Serialize a team's current roster (season-aggregate stats)."""
    out = []
    for p in team.roster or []:
        out.append({
            "name": p.name,
            "player_id": p.playerId,
            "position": p.position or "",
            "lineup_slot": p.lineupSlot or "",
            "pro_team": p.proTeam or "",
            "total_points": round(p.total_points or 0.0, 2),
            "injury_status": (p.injuryStatus or "").upper() if p.injuryStatus else "",
        })
    return out


def serialize_scoreboard(league: League, year: int) -> dict:
    """Return every season matchup with names + scores, ready for display."""
    s = league.settings
    reg_season = s.reg_season_count
    teams_by_id = {t.team_id: t for t in league.teams}
    status, playoff_weeks = _build_alive_status(league)

    def owner_name_of(t) -> str:
        if not t.owners:
            return "—"
        o = t.owners[0]
        return f"{o.get('firstName', '')} {o.get('lastName', '')}".strip() or "—"

    matchups: list[dict] = []
    seen: set = set()
    for t in league.teams:
        for week_idx, opp in enumerate(t.schedule):
            week = week_idx + 1
            opp_id = opp.team_id if hasattr(opp, "team_id") else opp
            is_bye = opp_id == t.team_id
            key = (week, frozenset([t.team_id, opp_id]))
            if key in seen:
                continue
            seen.add(key)

            outcome = t.outcomes[week_idx]
            t_score = round(t.scores[week_idx], 2)
            round_label = _matchup_round_label(
                week, t.team_id, opp_id, reg_season, status, playoff_weeks
            )

            if is_bye:
                matchups.append({
                    "week": week,
                    "is_playoff": week > reg_season,
                    "round_label": round_label,
                    "is_bye": True,
                    "team_a_id": t.team_id,
                    "team_a_name": t.team_name,
                    "team_a_owner": owner_name_of(t),
                    "team_a_score": t_score,
                    "team_b_id": t.team_id,
                    "team_b_name": "",
                    "team_b_owner": "",
                    "team_b_score": 0.0,
                    "winner_id": None,
                })
                continue

            opp_team = teams_by_id.get(opp_id)
            if not opp_team:
                continue
            opp_score = round(opp_team.scores[week_idx], 2)

            if outcome == "W":
                winner_id = t.team_id
            elif outcome == "L":
                winner_id = opp_id
            else:
                winner_id = None

            matchups.append({
                "week": week,
                "is_playoff": week > reg_season,
                "round_label": round_label,
                "is_bye": False,
                "team_a_id": t.team_id,
                "team_a_name": t.team_name,
                "team_a_owner": owner_name_of(t),
                "team_a_score": t_score,
                "team_b_id": opp_id,
                "team_b_name": opp_team.team_name,
                "team_b_owner": owner_name_of(opp_team),
                "team_b_score": opp_score,
                "winner_id": winner_id,
            })

    matchups.sort(key=lambda m: (m["week"], m["team_a_id"]))
    weeks = sorted({m["week"] for m in matchups})
    return {"year": year, "weeks": weeks, "matchups": matchups}


def serialize_box_scores(league: League, week: int) -> list[dict]:
    """Return all box scores for a single week with per-player lineups.

    Caller should ensure year >= 2019 — espn_api raises otherwise.
    """
    box_scores = league.box_scores(week)
    s = league.settings
    reg_season = s.reg_season_count
    is_playoff = week > reg_season

    def serialize_team(team_ref, score, projected, lineup) -> dict | None:
        if team_ref == 0 or not hasattr(team_ref, "team_id"):
            return None  # bye
        owners = team_ref.owners or []
        owner_name = "—"
        if owners:
            o = owners[0]
            owner_name = f"{o.get('firstName', '')} {o.get('lastName', '')}".strip() or "—"
        return {
            "team_id": team_ref.team_id,
            "team_name": team_ref.team_name,
            "owner_name": owner_name,
            "total_points": round(score, 2),
            "projected_points": round(projected, 2),
            "lineup": [
                {
                    "name": p.name,
                    "player_id": p.playerId,
                    "position": p.position or "",
                    "slot_position": p.slot_position or "",
                    "pro_team": p.proTeam or "",
                    "points": round(p.points, 2),
                    "projected_points": round(p.projected_points, 2),
                }
                for p in lineup
            ],
        }

    # Consolation/toilet-bowl matchups (neither team is in the real playoff
    # bracket) are excluded — ESPN data for these games is unreliable and
    # they don't represent meaningful competition.
    playoff_team_ids = {
        t.team_id for t in league.teams if t.standing <= s.playoff_team_count
    } if is_playoff else set()

    result = []
    for bs in box_scores:
        if is_playoff:
            home_id = bs.home_team.team_id if hasattr(bs.home_team, "team_id") else None
            away_id = bs.away_team.team_id if hasattr(bs.away_team, "team_id") else None
            # Skip if neither team made the playoffs (consolation bracket)
            if home_id not in playoff_team_ids and away_id not in playoff_team_ids:
                continue
        result.append({
            "week": week,
            "is_playoff": is_playoff,
            "matchup_type": bs.matchup_type,
            "home": serialize_team(bs.home_team, bs.home_score, bs.home_projected, bs.home_lineup),
            "away": serialize_team(bs.away_team, bs.away_score, bs.away_projected, bs.away_lineup),
        })
    return result


def serialize_playoffs(league: League) -> dict:
    """Return playoff teams + every matchup played in playoff weeks.

    Filters out toilet-bowl games (matchups where neither team made the
    playoffs). Byes are reported as a matchup where team_a_id == team_b_id.
    The frontend builds the bracket tree from this flat list.
    """
    s = league.settings
    playoff_team_ids = {
        t.team_id for t in league.teams if t.standing <= s.playoff_team_count
    }
    teams_by_id = {t.team_id: t for t in league.teams}

    teams = []
    for t in league.teams:
        if t.team_id not in playoff_team_ids:
            continue
        owner = t.owners[0] if t.owners else {}
        owner_name = f"{owner.get('firstName', '')} {owner.get('lastName', '')}".strip()
        teams.append({
            "team_id": t.team_id,
            "team_name": t.team_name,
            "owner_name": owner_name or "—",
            "seed": t.standing,
            "final_standing": t.final_standing,
        })

    matchups: list[dict] = []
    seen: set = set()
    for t in league.teams:
        if t.team_id not in playoff_team_ids:
            continue
        for week_idx in range(s.reg_season_count, len(t.outcomes)):
            week = week_idx + 1
            opp = t.schedule[week_idx]
            opp_id = opp.team_id if hasattr(opp, "team_id") else opp
            is_bye = opp_id == t.team_id

            if not is_bye and opp_id not in playoff_team_ids:
                continue

            key = (week, frozenset([t.team_id, opp_id]))
            if key in seen:
                continue
            seen.add(key)

            if is_bye:
                matchups.append({
                    "week": week,
                    "team_a_id": t.team_id,
                    "team_b_id": t.team_id,
                    "team_a_score": round(t.scores[week_idx], 2),
                    "team_b_score": round(t.scores[week_idx], 2),
                    "is_bye": True,
                    "winner_id": None,
                })
                continue

            opp_team = teams_by_id[opp_id]
            outcome = t.outcomes[week_idx]
            if outcome == "W":
                winner_id = t.team_id
            elif outcome == "L":
                winner_id = opp_id
            else:
                winner_id = None
            matchups.append({
                "week": week,
                "team_a_id": t.team_id,
                "team_b_id": opp_id,
                "team_a_score": round(t.scores[week_idx], 2),
                "team_b_score": round(opp_team.scores[week_idx], 2),
                "is_bye": False,
                "winner_id": winner_id,
            })

    playoff_weeks = sorted({m["week"] for m in matchups})
    return {
        "playoff_team_count": s.playoff_team_count,
        "reg_season_count": s.reg_season_count,
        "playoff_weeks": playoff_weeks,
        "teams": sorted(teams, key=lambda t: t["seed"]),
        "matchups": sorted(matchups, key=lambda m: (m["week"], m["team_a_id"])),
    }


def serialize_teams(league: League) -> list[dict]:
    """Every team in the season with its owners, record, playoff record,
    points, standing and weekly scores: the `teams` list of SeasonTeams.

    `scores` runs through playoff weeks too, with 0.0 for weeks not yet
    played, so callers slice it to games actually played.
    """
    reg_count = league.settings.reg_season_count
    playoff_count = league.settings.playoff_team_count

    result = []
    for t in league.teams:
        playoff_w, playoff_l = _playoff_record(t, reg_count, playoff_count)
        # Divide by games played, not reg_count: for a season in progress the
        # full schedule hasn't happened yet. Finished seasons are unaffected.
        games = t.wins + t.losses + t.ties
        avg_pf = t.points_for / games if games else 0.0
        avg_pa = t.points_against / games if games else 0.0
        result.append({
            "team_id": t.team_id,
            "team_name": t.team_name,
            "abbrev": t.team_abbrev,
            # The image the owner picked on ESPN, or "" for none. Any URL:
            # ESPN's own uploads, or a link to anywhere on the web.
            "logo_url": t.logo_url or "",
            "owners": [
                {
                    "id": o.get("id", ""),
                    "first_name": o.get("firstName", ""),
                    "last_name": o.get("lastName", ""),
                }
                for o in t.owners
            ],
            "wins": t.wins,
            "losses": t.losses,
            "ties": t.ties,
            "playoff_wins": playoff_w,
            "playoff_losses": playoff_l,
            "points_for": t.points_for,
            "points_against": t.points_against,
            "avg_points_for": round(avg_pf, 2),
            "avg_points_against": round(avg_pa, 2),
            "avg_plus_minus": round(avg_pf - avg_pa, 2),
            "final_standing": t.final_standing,
            "standing": t.standing,
            "scores": list(t.scores),
        })
    return result
