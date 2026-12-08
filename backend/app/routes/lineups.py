"""Lineup management: each team's points against its max PF, by season and
across every season from 2019 on (box scores start then)."""

from fastapi import APIRouter, Depends, HTTPException

from .. import loaders
from ..deps import LeagueContext, get_user_league
from ..errors import espn_failure
from ..lineups import aggregate_seasons
from ..schemas import LeagueLineupsAggregate, SeasonLineups

router = APIRouter()


@router.get("/api/leagues/{league_id}/seasons/{year}/lineups", response_model=SeasonLineups)
def lineups_for_year(year: int, refresh: bool = False, ctx: LeagueContext = Depends(get_user_league)):
    """Each team's points against its max PF (the best lineup its roster
    allowed), week by week with the lineup calls that cost points, and in
    total for the regular season and the playoffs (2019 on)."""
    if year < 2019:
        raise HTTPException(
            status_code=400,
            detail="Lineups require seasons from 2019 onward (box-score data).",
        )
    try:
        return loaders._compute_lineups_for_year(ctx.espn_league_id, year, ctx.espn_s2, ctx.swid, refresh)
    except Exception as e:
        raise espn_failure(e, "loading ESPN data") from e


@router.get("/api/leagues/{league_id}/lineups/aggregate", response_model=LeagueLineupsAggregate)
def lineups_aggregate(refresh: bool = False, ctx: LeagueContext = Depends(get_user_league)):
    """Every owner's points against max PF summed across every season from
    2019 on, and the league's ten worst lineup weeks."""
    try:
        all_years = loaders.discover_years(ctx.espn_league_id, espn_s2=ctx.espn_s2, swid=ctx.swid)
    except Exception as e:
        raise espn_failure(e, "discovering seasons") from e
    years = [y for y in all_years if y >= 2019]
    if not years:
        raise HTTPException(status_code=400, detail="No seasons with box-score data (2019+) found.")
    seasons = []
    missing_weeks: dict[int, list[int]] = {}
    for year in years:
        try:
            season = loaders._compute_lineups_for_year(ctx.espn_league_id, year, ctx.espn_s2, ctx.swid, refresh)
        except Exception as e:
            raise espn_failure(e, f"season {year}") from e
        if season.get("missing_weeks"):
            missing_weeks[year] = season["missing_weeks"]
        seasons.append(season)
    owners, worst = aggregate_seasons(seasons)
    return {
        "league_id": ctx.espn_league_id,
        "years": years,
        "owners": owners,
        "worst_weeks": worst,
        "missing_weeks": missing_weeks,
    }
