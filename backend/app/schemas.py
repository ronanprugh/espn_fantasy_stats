"""Pydantic models for request bodies and responses: the API contract.

Every endpoint in main.py declares one of these as its `response_model`, so
FastAPI validates (and filters) what goes out. The frontend's types in
`frontend/src/api.ts` mirror these by hand: change both together.
"""

import datetime as dt
from pydantic import BaseModel, Field
from typing import Dict, List


class LoginRequest(BaseModel):
    username: str
    password: str


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)


class CreateApiTokenRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)


class ApiTokenInfo(BaseModel):
    id: int
    name: str
    # The token's first characters, to tell tokens apart; never the token.
    prefix: str
    created_at: dt.datetime
    last_used_at: dt.datetime | None


class ApiTokenCreated(ApiTokenInfo):
    # Shown once, at creation. Only its hash is stored.
    token: str


class TradePlayer(BaseModel):
    player_id: int
    name: str
    position: str
    # What the player scored for the side that received him, from the trade's
    # week on: in starting slots (decides the winner) and on the bench.
    started_points: float
    bench_points: float
    weeks_started: int
    # Wins above replacement from his starts for that side.
    war: float


class TradeSentPlayer(BaseModel):
    player_id: int
    name: str
    position: str


class TradeSide(BaseModel):
    team_id: int
    team_name: str
    owner_id: str
    owner_name: str
    received: List[TradePlayer]
    sent: List[TradeSentPlayer]
    started_points: float
    # The new players' WAR, which decides the trade.
    war: float
    # The team's points per game since the trade, and had it kept the players
    # it sent; over `games` completed games (none yet: null).
    ppg: float | None
    ppg_if_kept: float | None
    games: int


class Trade(BaseModel):
    # The season the trade belongs to.
    year: int
    # ESPN's activity id.
    uid: str
    # Milliseconds since the epoch, as ESPN reports it.
    date: int
    week: int
    sides: List[TradeSide]
    winner_team_id: int | None
    # The winner's lead in WAR (wins).
    margin: float


class Move(BaseModel):
    year: int
    date: int
    week: int
    # "waiver", "free_agent" or "drop"
    kind: str
    team_id: int
    team_name: str
    owner_id: str
    owner_name: str
    added: List[TradeSentPlayer]
    dropped: List[TradeSentPlayer]
    # Waiver budget spent, where the league uses one.
    bid: int


class SeasonMoves(BaseModel):
    league_id: int
    year: int
    supported: bool
    # ESPN returned no transactions at all for a season that was played.
    unavailable: bool = False
    moves: List[Move]


class LeagueMoves(BaseModel):
    league_id: int
    years: List[int]
    # Played seasons ESPN returned no transactions for.
    unavailable_years: List[int] = []
    moves: List[Move]


class LeagueTrades(BaseModel):
    league_id: int
    years: List[int]
    # Played seasons ESPN returned no transactions for.
    unavailable_years: List[int] = []
    # Seasons whose trades were rebuilt from rosters: how many trades ESPN
    # says went through, to compare with how many were rebuilt.
    espn_trade_counts: Dict[int, int] = {}
    trades: List[Trade]


class SeasonTrades(BaseModel):
    league_id: int
    year: int
    # ESPN keeps trades from 2019 on.
    supported: bool
    # ESPN returned no transactions at all for a season that was played.
    unavailable: bool = False
    # For a season rebuilt from rosters: how many trades ESPN says went
    # through. Null otherwise.
    espn_trade_count: int | None = None
    trades: List[Trade]


class UserResponse(BaseModel):
    id: int
    username: str
    # Required on purpose: a default here silently shipped is_admin=False from
    # /auth/login, which hid every admin-only control until the next page load.
    is_admin: bool


class SignupRequest(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=8)
    invite_code: str


class GenerateInviteRequest(BaseModel):
    expires_in_hours: int = Field(..., description="Must be 1, 6, 12, or 24")
    max_uses: int = Field(default=1, ge=1)


class InviteCodeResponse(BaseModel):
    code: str
    expires_at: str


class LeagueSummary(BaseModel):
    id: int
    espn_league_id: int
    display_name: str
    favorite_owner_id: str | None = None


class CreateLeagueRequest(BaseModel):
    espn_league_id: int
    display_name: str
    espn_s2: str | None = None
    swid: str | None = None


class UpdateLeagueRequest(BaseModel):
    display_name: str | None = None
    espn_s2: str | None = None
    swid: str | None = None
    favorite_owner_id: str | None = None
    # When True, clears the favorite. (Distinguishes from "leave unchanged".)
    clear_favorite: bool = False


class LeagueInfo(BaseModel):
    espn_league_id: int
    display_name: str
    years: List[int]


class TeamHubPlayer(BaseModel):
    name: str
    player_id: int
    position: str
    lineup_slot: str
    pro_team: str
    total_points: float
    injury_status: str = ""


class TeamHubLastMatchup(BaseModel):
    year: int
    week: int
    round_label: str
    is_playoff: bool
    own_team_id: int
    own_team_name: str
    own_score: float
    opp_team_id: int
    opp_team_name: str
    opp_owner_name: str
    opp_score: float
    result: str  # 'W', 'L', 'T', 'U'


class TeamHubAccolades(BaseModel):
    championships: int
    runner_ups: int
    third_places: int
    last_places: int
    championship_years: List[int]
    runner_up_years: List[int]
    third_place_years: List[int]
    last_place_years: List[int]


class RecordEntry(BaseModel):
    value: float
    year: int
    week: int
    opponent: str
    own_team_id: int
    opp_team_id: int


class TeamHubRecords(BaseModel):
    highest_score: RecordEntry | None
    lowest_score: RecordEntry | None
    biggest_win_margin: RecordEntry | None
    biggest_loss_margin: RecordEntry | None
    longest_win_streak: int
    longest_loss_streak: int


class TeamHubGame(BaseModel):
    """A single game on the team's season schedule."""
    week: int
    round_label: str
    is_playoff: bool
    is_bye: bool
    own_team_id: int
    own_team_name: str
    own_score: float
    opp_team_id: int | None
    opp_team_name: str
    opp_owner_name: str
    opp_score: float
    result: str  # 'W', 'L', 'T', 'U' for non-byes; 'BYE' for byes


class PositionTeamStats(BaseModel):
    team_id: int
    team_name: str
    owner_id: str
    owner_name: str
    total_points: float
    games_played: int
    avg_ppg: float
    playoff_points: float
    playoff_games: int
    playoff_ppg: float
    made_playoffs: bool


class SeasonPositionStats(BaseModel):
    position: str
    teams: List[PositionTeamStats]


class SeasonPositionalStats(BaseModel):
    league_id: int
    year: int
    reg_season_count: int
    positions: List[SeasonPositionStats]
    # Weeks ESPN wouldn't serve when these were built: left out of the
    # totals for now, and tried again after the next refresh point.
    missing_weeks: List[int] = []


class PositionOwnerAggregate(BaseModel):
    owner_id: str
    owner_name: str
    current_team_name: str
    seasons_with_data: int
    total_points: float
    games_played: int
    avg_ppg: float
    playoff_points: float
    playoff_games: int
    playoff_ppg: float


class PositionAggregate(BaseModel):
    position: str
    owners: List[PositionOwnerAggregate]


class LeaguePositionalAggregate(BaseModel):
    league_id: int
    years: List[int]
    positions: List[PositionAggregate]
    # Season -> weeks ESPN wouldn't serve, left out of the totals for now.
    missing_weeks: Dict[int, List[int]] = {}


class LineupPlayer(BaseModel):
    player_id: int | None = None
    name: str
    position: str
    # The slot he was in that week (BE for the bench).
    slot: str
    points: float
    # For a bench player who belonged in the best lineup: the slot he'd have filled.
    optimal_slot: str | None = None


class LineupWeek(BaseModel):
    week: int
    # "regular", "playoff" (championship bracket) or "consolation".
    kind: str
    team_id: int
    actual_points: float
    # Max PF: the most the roster (bench included, IR not) could have scored.
    optimal_points: float
    missed_points: float
    # actual_points / optimal_points, 0-1.
    efficiency: float
    bench_points: float
    should_have_started: List[LineupPlayer]
    should_have_sat: List[LineupPlayer]
    opponent_team_id: int | None = None
    opponent_points: float | None = None
    result: str | None = None  # W, L or T
    # Lost or tied, but the best lineup would have won.
    optimal_would_win: bool


class LineupSummary(BaseModel):
    games: int
    actual_points: float
    optimal_points: float
    missed_points: float
    missed_per_game: float
    efficiency: float
    # Weeks the best lineup was the one set.
    perfect_weeks: int
    # Games lost (or tied) that the best lineup would have won.
    losses_to_lineup: int


class LineupTeam(BaseModel):
    team_id: int
    team_name: str
    logo_url: str = ""
    owner_id: str
    owner_name: str
    regular_season: LineupSummary
    playoffs: LineupSummary
    weeks: List[LineupWeek]


class SeasonLineups(BaseModel):
    league_id: int
    year: int
    reg_season_count: int
    # The league's starting slots and how many of each.
    slot_counts: Dict[str, int]
    # Most efficient first (regular season).
    teams: List[LineupTeam]
    missing_weeks: List[int] = []


class LineupOwnerAggregate(BaseModel):
    owner_id: str
    owner_name: str
    current_team_name: str
    current_logo_url: str = ""
    seasons_with_data: int
    regular_season: LineupSummary
    playoffs: LineupSummary


class LineupBlunder(LineupWeek):
    """One team-week, with whose it was: for the all-time list of the most
    points left on the bench."""
    year: int
    owner_id: str
    owner_name: str
    team_name: str


class LeagueLineupsAggregate(BaseModel):
    league_id: int
    years: List[int]
    # Most efficient first (regular season).
    owners: List[LineupOwnerAggregate]
    # The most points left on the bench in a week, most first.
    worst_weeks: List[LineupBlunder]
    missing_weeks: Dict[int, List[int]] = {}


class TeamHub(BaseModel):
    owner_id: str
    owner_name: str
    current_team_name: str  # most-recent team name (stable identity)

    # Year-specific (what the page is currently displaying)
    selected_year: int
    selected_team_id: int
    selected_team_name: str
    # The team's logo that season, or "".
    selected_logo_url: str = ""
    selected_finish: int
    selected_avg_pf: float

    # All-time aggregates (don't change as the year selector moves)
    seasons_played: int
    avg_finish: float
    career_avg_pf: float
    ppr_avg_pf: float | None = None
    half_ppr_avg_pf: float | None = None
    standard_avg_pf: float | None = None

    # Years this owner has data for, ascending — for the year dropdown
    available_years: List[int]

    roster: List[TeamHubPlayer]
    last_matchup: TeamHubLastMatchup | None
    schedule: List[TeamHubGame]
    accolades: TeamHubAccolades
    records: TeamHubRecords


class Owner(BaseModel):
    id: str
    first_name: str
    last_name: str


class Team(BaseModel):
    team_id: int
    team_name: str
    abbrev: str
    # The team's logo on ESPN, or "" for none.
    logo_url: str = ""
    owners: List[Owner]
    wins: int
    losses: int
    ties: int
    playoff_wins: int
    playoff_losses: int
    points_for: float
    points_against: float
    avg_points_for: float
    avg_points_against: float
    avg_plus_minus: float
    final_standing: int
    standing: int
    scores: List[float]


class SeasonTeams(BaseModel):
    league_id: int
    year: int
    scoring_type: str = "standard"  # 'ppr', 'half_ppr', or 'standard'
    teams: List[Team]


class AllSeasons(BaseModel):
    league_id: int
    years: List[int]
    seasons: List[SeasonTeams]


class CloseGameRecord(BaseModel):
    team_id: int
    wins: int
    losses: int
    ties: int


class SeasonCloseGames(BaseModel):
    year: int
    records: List[CloseGameRecord]


class CloseGames(BaseModel):
    league_id: int
    margin: float
    seasons: List[SeasonCloseGames]


class BestGameSide(BaseModel):
    team_id: int
    team_name: str
    logo_url: str = ""
    owner_id: str | None
    owner_name: str
    score: float


class BestGame(BaseModel):
    year: int
    week: int
    is_playoff: bool
    round_label: str
    # A tie has no winner; `winner` is then just the first team.
    is_tie: bool
    winner: BestGameSide
    loser: BestGameSide
    total: float
    margin: float
    losers_score: float
    # Percentile ranks (0–100) within the game's season.
    total_pct: float
    close_pct: float
    # The geometric mean of total_pct and close_pct.
    excitement: float


class SeasonBestGames(BaseModel):
    year: int
    # Played games in the season, all of them ranked.
    games_played: int
    games: List[BestGame]


class BestGames(BaseModel):
    league_id: int
    limit: int
    seasons: List[SeasonBestGames]
    # Every season's games together; null when one season was asked for.
    all_time: List[BestGame] | None


class OwnerAggregate(BaseModel):
    owner_id: str
    owner_name: str
    team_names: List[str]
    # The latest season's logo, or "".
    logo_url: str = ""
    seasons_played: int
    avg_finish: float
    wins: int
    losses: int
    ties: int
    playoff_wins: int
    playoff_losses: int
    points_for: float
    points_against: float
    avg_points_for: float
    avg_points_against: float
    avg_plus_minus: float


class LeagueAggregate(BaseModel):
    league_id: int
    start_year: int
    end_year: int
    years: List[int]
    owners: List[OwnerAggregate]


class PlayoffTeam(BaseModel):
    team_id: int
    team_name: str
    owner_name: str
    seed: int
    final_standing: int


class PlayoffMatchup(BaseModel):
    week: int
    team_a_id: int
    team_b_id: int
    team_a_score: float
    team_b_score: float
    is_bye: bool
    winner_id: int | None


class SeasonPlayoffs(BaseModel):
    league_id: int
    year: int
    playoff_team_count: int
    reg_season_count: int
    playoff_weeks: List[int]
    teams: List[PlayoffTeam]
    matchups: List[PlayoffMatchup]


class OwnerSeason(BaseModel):
    year: int
    team_name: str
    seed: int
    final_standing: int
    wins: int
    losses: int
    ties: int
    playoff_wins: int
    playoff_losses: int
    points_for: float
    points_against: float
    avg_points_for: float
    avg_points_against: float
    avg_plus_minus: float
    # True while the season has no final standings yet; final_standing is then
    # the current regular-season standing, not a finish.
    in_progress: bool = False


class OwnerHistory(BaseModel):
    owner_id: str
    owner_name: str
    current_team_name: str
    # The latest season's logo, or "".
    current_logo_url: str = ""
    seasons: List[OwnerSeason]


class LeagueOwnerHistory(BaseModel):
    league_id: int
    years: List[int]
    owners: List[OwnerHistory]


class HeadToHeadMatchup(BaseModel):
    year: int
    week: int
    is_playoff: bool
    round_label: str
    owner_a_team_id: int
    owner_b_team_id: int
    owner_a_team_name: str
    owner_b_team_name: str
    owner_a_score: float
    owner_b_score: float
    winner_owner_id: str | None


class ScoreboardMatchup(BaseModel):
    week: int
    is_playoff: bool
    round_label: str
    is_bye: bool
    team_a_id: int
    team_a_name: str
    team_a_owner: str
    team_a_score: float
    team_b_id: int
    team_b_name: str
    team_b_owner: str
    team_b_score: float
    winner_id: int | None


class SeasonScoreboard(BaseModel):
    league_id: int
    year: int
    weeks: List[int]
    matchups: List[ScoreboardMatchup]


class BoxPlayer(BaseModel):
    name: str
    player_id: int
    position: str
    slot_position: str
    pro_team: str
    points: float
    projected_points: float


class BoxScoreTeam(BaseModel):
    team_id: int
    team_name: str
    owner_name: str
    total_points: float
    projected_points: float
    lineup: List[BoxPlayer]


class BoxScoreMatchup(BaseModel):
    week: int
    is_playoff: bool
    matchup_type: str
    home: BoxScoreTeam | None
    away: BoxScoreTeam | None


class RosterPlayer(BaseModel):
    player_id: int
    name: str
    position: str
    slot_position: str
    pro_team: str


class RosterSnapshot(BaseModel):
    week: int
    players: List[RosterPlayer]


class SeasonRosters(BaseModel):
    """A team's roster at the start of a season and at its end (2019 on),
    from the box scores of its first and last games."""

    league_id: int
    year: int
    team_id: int
    # False before 2019: ESPN keeps no box scores.
    supported: bool
    # The season isn't over: `end` is the latest week played, not the last.
    in_progress: bool
    start: RosterSnapshot | None = None
    end: RosterSnapshot | None = None


class WeekBoxScores(BaseModel):
    league_id: int
    year: int
    week: int
    matchups: List[BoxScoreMatchup]


class RivalryLastMeeting(BaseModel):
    year: int
    week: int
    result: str  # 'W', 'L' or 'T', from the owner's side
    score: float
    opponent_score: float
    is_playoff: bool
    own_team_id: int
    opponent_team_id: int


class Rivalry(BaseModel):
    opponent_id: str
    opponent_name: str
    opponent_team_name: str
    meetings: int
    wins: int
    losses: int
    ties: int
    points_for: float
    points_against: float
    avg_pf: float | None
    avg_pa: float | None
    playoff_meetings: int
    playoff_wins: int
    playoff_losses: int
    last_meeting: RivalryLastMeeting | None


class RivalrySummary(BaseModel):
    owner_id: str
    owner_name: str
    owner_team_name: str
    opponents: List[Rivalry]


class HeadToHeadStats(BaseModel):
    owner_a_id: str
    owner_b_id: str
    owner_a_name: str
    owner_b_name: str
    owner_a_team_name: str
    owner_b_team_name: str
    total_matchups: int
    owner_a_wins: int
    owner_b_wins: int
    ties: int
    owner_a_total_pf: float
    owner_b_total_pf: float
    owner_a_avg_pf: float
    owner_b_avg_pf: float
    playoff_matchups: int
    owner_a_playoff_wins: int
    owner_b_playoff_wins: int
    playoff_ties: int
    matchups: List[HeadToHeadMatchup]


# --------------------------------------------------------------------------- #
# Power rankings
# --------------------------------------------------------------------------- #


class PowerRankingPostSummary(BaseModel):
    id: int
    season: int
    week: int
    posted_at: str
    title: str
    author: str
    is_guest: bool
    kind: str
    format: str
    has_image: bool
    has_entries: bool
    note: str | None


class PowerRankingPost(PowerRankingPostSummary):
    text: str


class PowerRankingEntry(BaseModel):
    team_id: int
    rank: int
    # Places moved since the previous week's rankings (posted or carried);
    # positive is up. None in a season's first week.
    change: int | None
    # The movement as the author wrote it ("+3", "-"), posted weeks only.
    posted_change: str | None
    record: str
    # Place in the standings entering the week (win %, then points for).
    standing: int | None
    points_for: float
    written_name: str
    blurb: str


class PowerRankingWeek(BaseModel):
    week: int
    # "posted", "carried_forward" or "carried_back"
    source: str
    source_week: int
    post_id: int | None
    extra_post_ids: list[int]
    entries: list[PowerRankingEntry]
    # [team_a_id, team_b_id, winner_id] for each regular-season game played.
    games: list[list[int | None]]


class PowerRankingTeam(BaseModel):
    team_id: int
    team_name: str
    owner_id: str
    owner_name: str
    final_standing: int | None
    reg_standing: int | None


class PowerRankingSeason(BaseModel):
    season: int
    reg_weeks: int
    last_week: int
    live: bool
    teams: list[PowerRankingTeam]
    weeks: list[PowerRankingWeek]
    previews: list[int]


class PowerRankings(BaseModel):
    league_id: int
    primary_author: str | None
    posts: list[PowerRankingPostSummary]
    seasons: list[PowerRankingSeason]


class PowerRankingImportEntry(BaseModel):
    rank: int
    team_id: int | None = None
    team_name: str | None = None
    record: str | None = None
    change: str | None = None
    blurb: str | None = None


class PowerRankingImportPost(BaseModel):
    season: int
    week: int
    posted_at: str
    title: str | None = None
    author: str | None = None
    kind: str = "rankings"
    format: str = "text"
    text: str | None = None
    note: str | None = None
    image_base64: str | None = None
    image_mime: str | None = None
    entries: list[PowerRankingImportEntry] = []


class PowerRankingImport(BaseModel):
    posts: list[PowerRankingImportPost]


class PowerRankingImportResult(BaseModel):
    posts: int
    rankings: int
    seasons: list[int]
