/**
 * The backend API client: one typed function per endpoint, and the response
 * types, which mirror backend/app/schemas.py by hand (change both together).
 *
 * Every request goes through jsonFetch: it adds BASE_PATH, sends the session
 * cookie, turns errors into readable messages (RETRYABLE_ERRORS marks the ones
 * worth retrying) and announces an expired session (SESSION_EXPIRED_EVENT).
 */
import { BASE_PATH } from './base'

// All fetches use credentials:'include' so the session cookie is sent.
// Root-relative URLs get the base-path prefix here — fetch() is not aware
// of it, and every caller in this file passes a plain '/api/...' string.
const baseFetch = (input: RequestInfo, init: RequestInit = {}) =>
  fetch(
    typeof input === 'string' && input.startsWith('/')
      ? `${BASE_PATH}${input}`
      : input,
    { ...init, credentials: 'include' },
  )

/**
 * Fired when an API call comes back 401. The backend uses 401 only for "no
 * valid session" (wrong passwords are 400s), so for a signed-in user it means
 * the session expired; AuthContext drops the user and App sends them to login.
 * Login's own 401 also fires it, harmlessly, since nobody is signed in yet.
 */
export const SESSION_EXPIRED_EVENT = 'session-expired'

const NETWORK_ERROR = "Couldn't reach the server. Check your connection and try again."
const SERVER_ERROR =
  "Couldn't load this right now. The server or ESPN may be slow; try again in a minute."

/** The message to show for a caught error: its own message when it's an
 * Error that has one (every api.ts failure is), else `fallback`. */
export function errorMessage(e: unknown, fallback: string): string {
  return e instanceof Error && e.message ? e.message : fallback
}

/** Messages for failures worth retrying; ErrorMessage offers a retry for these. */
export const RETRYABLE_ERRORS: ReadonlySet<string> = new Set([NETWORK_ERROR, SERVER_ERROR])

async function jsonFetch<T>(url: string, init: RequestInit = {}): Promise<T> {
  let r: Response
  try {
    r = await baseFetch(url, init)
  } catch {
    throw Object.assign(new Error(NETWORK_ERROR), { status: 0 })
  }
  if (!r.ok) {
    const body = await r.json().catch(() => ({}))
    if (r.status === 401) window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT))
    // 4xx details are written for people ("Week 6 of 2026 hasn't been played
    // yet."). 5xx details are exception text, and a gateway timeout from
    // Vercel or Render has no JSON body at all, so those get a plain message
    // and the original goes to the console.
    let message: string
    if (r.status >= 500) {
      if (body.detail) console.error(`${url} failed (${r.status}): ${body.detail}`)
      message = SERVER_ERROR
    } else {
      message = body.detail ?? `Request failed (${r.status}).`
    }
    throw Object.assign(new Error(message), { status: r.status })
  }
  return r.json()
}

// --------------------------------------------------------------------- //
// Auth
// --------------------------------------------------------------------- //

export type AuthUser = { id: number; username: string; is_admin: boolean }

export async function fetchAuthMe(): Promise<AuthUser> {
  return jsonFetch<AuthUser>('/api/auth/me')
}

export async function login(username: string, password: string): Promise<AuthUser> {
  return jsonFetch<AuthUser>('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
}

export async function logout(): Promise<void> {
  await jsonFetch('/api/auth/logout', { method: 'POST' })
}

export async function signup(
  username: string,
  password: string,
  invite_code: string,
): Promise<AuthUser> {
  return jsonFetch<AuthUser>('/api/auth/signup', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password, invite_code }),
  })
}

export async function generateInvite(
  expires_in_hours: 1 | 6 | 12 | 24,
  max_uses: number,
): Promise<{ code: string; expires_at: string }> {
  return jsonFetch('/api/admin/invite', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expires_in_hours, max_uses }),
  })
}

export type TradePlayer = {
  player_id: number
  name: string
  position: string
  /** Scored for the side that received him, from the trade's week on. */
  started_points: number
  bench_points: number
  weeks_started: number
  /** Wins above replacement from his starts for that side. */
  war: number
}

export type TradeSide = {
  team_id: number
  team_name: string
  owner_id: string
  owner_name: string
  received: TradePlayer[]
  sent: { player_id: number; name: string; position: string }[]
  /** Starting points from the players received. */
  started_points: number
  /** The players received's WAR: decides the winner. */
  war: number
  /** The team's points per game since the trade, and had it kept the players
   * it sent, over `games` completed games (null before any). */
  ppg: number | null
  ppg_if_kept: number | null
  games: number
}

export type Trade = {
  /** The season it belongs to. */
  year: number
  /** ESPN's activity id. */
  uid: string
  /** Milliseconds since the epoch. */
  date: number
  week: number
  sides: TradeSide[]
  winner_team_id: number | null
  /** The winner's lead in WAR (wins). */
  margin: number
}

export type SeasonTrades = {
  league_id: number
  year: number
  /** ESPN keeps trades from 2019 on. */
  supported: boolean
  /** ESPN returned no transactions at all for this season, though it was
   * played: its trades are unknown, not zero. Older servers omit it. */
  unavailable?: boolean
  /** For a season rebuilt from rosters: how many trades ESPN says went
   * through, to compare with how many were rebuilt. Null otherwise. */
  espn_trade_count?: number | null
  trades: Trade[]
}

export type MoveKind = 'waiver' | 'free_agent' | 'drop'

export type Move = {
  year: number
  date: number
  week: number
  kind: MoveKind
  team_id: number
  team_name: string
  owner_id: string
  owner_name: string
  added: { player_id: number; name: string; position: string }[]
  dropped: { player_id: number; name: string; position: string }[]
  /** Waiver budget spent, where the league uses one. */
  bid: number
}

export type SeasonMoves = {
  league_id: number
  year: number
  supported: boolean
  /** As on SeasonTrades. */
  unavailable?: boolean
  moves: Move[]
}

/** Waiver claims, free-agent pickups and drops (trades are fetchTrades). */
export async function fetchMoves(leagueId: number, year: number): Promise<SeasonMoves> {
  return jsonFetch<SeasonMoves>(`/api/leagues/${leagueId}/seasons/${year}/transactions`)
}

export async function fetchTrades(leagueId: number, year: number): Promise<SeasonTrades> {
  return jsonFetch<SeasonTrades>(`/api/leagues/${leagueId}/seasons/${year}/trades`)
}

export type ApiToken = {
  id: number
  name: string
  /** The token's first characters, to tell tokens apart. */
  prefix: string
  created_at: string
  last_used_at: string | null
}

export async function fetchApiTokens(): Promise<ApiToken[]> {
  return jsonFetch<ApiToken[]>('/api/me/tokens')
}

/** The full token is in the response once, and never again. */
export async function createApiToken(name: string): Promise<ApiToken & { token: string }> {
  return jsonFetch('/api/me/tokens', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name }),
  })
}

export async function revokeApiToken(id: number): Promise<void> {
  await jsonFetch(`/api/me/tokens/${id}`, { method: 'DELETE' })
}

export async function changePassword(
  current_password: string,
  new_password: string,
): Promise<void> {
  await jsonFetch('/api/auth/change_password', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ current_password, new_password }),
  })
}

// --------------------------------------------------------------------- //
// League management (per-user)
// --------------------------------------------------------------------- //

export type LeagueSummary = {
  id: number
  espn_league_id: number
  display_name: string
  favorite_owner_id: string | null
}

export type LeagueInfo = {
  espn_league_id: number
  display_name: string
  years: number[]
}

export async function fetchMyLeagues(): Promise<LeagueSummary[]> {
  return jsonFetch<LeagueSummary[]>('/api/me/leagues')
}

export async function createLeague(payload: {
  espn_league_id: number
  display_name: string
  espn_s2?: string
  swid?: string
}): Promise<LeagueSummary> {
  return jsonFetch<LeagueSummary>('/api/me/leagues', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export async function deleteLeague(id: number): Promise<void> {
  await jsonFetch(`/api/me/leagues/${id}`, { method: 'DELETE' })
}

export async function updateLeague(
  id: number,
  payload: {
    display_name?: string
    espn_s2?: string
    swid?: string
    favorite_owner_id?: string
    clear_favorite?: boolean
  },
): Promise<LeagueSummary> {
  return jsonFetch<LeagueSummary>(`/api/me/leagues/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export async function fetchLeagueInfo(espnLeagueId: number): Promise<LeagueInfo> {
  return jsonFetch<LeagueInfo>(`/api/leagues/${espnLeagueId}/info`)
}

// --------------------------------------------------------------------- //
// ESPN data — all scoped to a user-owned ESPN league_id
// --------------------------------------------------------------------- //

export type Owner = { id: string; first_name: string; last_name: string }

export type Team = {
  team_id: number
  team_name: string
  abbrev: string
  /** The team's logo on ESPN, "" for none. Optional: an older backend
   * doesn't send it. */
  logo_url?: string
  owners: Owner[]
  wins: number
  losses: number
  ties: number
  playoff_wins: number
  playoff_losses: number
  points_for: number
  points_against: number
  avg_points_for: number
  avg_points_against: number
  avg_plus_minus: number
  final_standing: number
  standing: number
  scores: number[]
}

export type SeasonTeams = {
  league_id: number
  year: number
  scoring_type: 'ppr' | 'half_ppr' | 'standard'
  teams: Team[]
}

export async function fetchTeams(
  leagueId: number,
  year: number,
  refresh = false,
): Promise<SeasonTeams> {
  const url = `/api/leagues/${leagueId}/seasons/${year}/teams${refresh ? '?refresh=true' : ''}`
  return jsonFetch<SeasonTeams>(url)
}

export type AllSeasons = {
  league_id: number
  years: number[]
  seasons: SeasonTeams[]
}

export async function fetchAllSeasons(
  leagueId: number,
  refresh = false,
): Promise<AllSeasons> {
  const url = `/api/leagues/${leagueId}/seasons${refresh ? '?refresh=true' : ''}`
  return jsonFetch<AllSeasons>(url)
}

export type CloseGameRecord = { team_id: number; wins: number; losses: number; ties: number }

export type CloseGames = {
  league_id: number
  /** Games decided by fewer than this many points count as close. */
  margin: number
  seasons: { year: number; records: CloseGameRecord[] }[]
}

export async function fetchCloseGames(leagueId: number, refresh = false): Promise<CloseGames> {
  const url = `/api/leagues/${leagueId}/close_games${refresh ? '?refresh=true' : ''}`
  return jsonFetch<CloseGames>(url)
}

/** One side of a best game. */
export type BestGameSide = {
  team_id: number
  team_name: string
  logo_url?: string
  owner_id: string | null
  owner_name: string
  score: number
}

/** A played game with how exciting it was: high-scoring and close. */
export type BestGame = {
  year: number
  week: number
  is_playoff: boolean
  round_label: RoundLabel
  /** A tie has no winner; `winner` is then just the first team. */
  is_tie: boolean
  winner: BestGameSide
  loser: BestGameSide
  total: number
  margin: number
  losers_score: number
  /** Percentile ranks (0–100) within the game's season. */
  total_pct: number
  close_pct: number
  /** The geometric mean of total_pct and close_pct, 0–100. */
  excitement: number
}

export type BestGames = {
  league_id: number
  limit: number
  seasons: { year: number; games_played: number; games: BestGame[] }[]
  /** Every season's games together; null when one season was asked for. */
  all_time: BestGame[] | null
}

/** The most exciting games of each season and of all time, or of one `year`. */
export async function fetchBestGames(leagueId: number, year?: number): Promise<BestGames> {
  const q = year != null ? `?year=${year}` : ''
  return jsonFetch<BestGames>(`/api/leagues/${leagueId}/best_games${q}`)
}

export type OwnerAggregate = {
  owner_id: string
  owner_name: string
  team_names: string[]
  /** The latest season's logo, "" for none. */
  logo_url?: string
  seasons_played: number
  avg_finish: number
  wins: number
  losses: number
  ties: number
  playoff_wins: number
  playoff_losses: number
  points_for: number
  points_against: number
  avg_points_for: number
  avg_points_against: number
  avg_plus_minus: number
}

export type LeagueAggregate = {
  league_id: number
  start_year: number
  end_year: number
  years: number[]
  owners: OwnerAggregate[]
}

export async function fetchAggregate(
  leagueId: number,
  refresh = false,
): Promise<LeagueAggregate> {
  const url = `/api/leagues/${leagueId}/aggregate${refresh ? '?refresh=true' : ''}`
  return jsonFetch<LeagueAggregate>(url)
}

export type PlayoffTeam = {
  team_id: number
  team_name: string
  owner_name: string
  seed: number
  final_standing: number
}

export type PlayoffMatchup = {
  week: number
  team_a_id: number
  team_b_id: number
  team_a_score: number
  team_b_score: number
  is_bye: boolean
  winner_id: number | null
}

export type SeasonPlayoffs = {
  league_id: number
  year: number
  playoff_team_count: number
  reg_season_count: number
  playoff_weeks: number[]
  teams: PlayoffTeam[]
  matchups: PlayoffMatchup[]
}

export async function fetchPlayoffs(
  leagueId: number,
  year: number,
  refresh = false,
): Promise<SeasonPlayoffs> {
  const url = `/api/leagues/${leagueId}/seasons/${year}/playoffs${refresh ? '?refresh=true' : ''}`
  return jsonFetch<SeasonPlayoffs>(url)
}

export type OwnerSeason = {
  /* Power rank fields are not sent by the server: Trends (ComparePage) fills them
   * in from the power rankings so they can be plotted like any other stat. */
  pr_avg?: number | null
  pr_preseason?: number | null
  pr_final?: number | null
  pr_weeks_at_1?: number | null
  year: number
  team_name: string
  seed: number
  final_standing: number
  wins: number
  losses: number
  ties: number
  playoff_wins: number
  playoff_losses: number
  points_for: number
  points_against: number
  avg_points_for: number
  avg_points_against: number
  avg_plus_minus: number
  /** True while the season has no final standings, so final_standing is the
   * current standing. Absent from an API older than this field. */
  in_progress?: boolean
}

export type OwnerHistory = {
  owner_id: string
  owner_name: string
  current_team_name: string
  /** The latest season's logo, "" for none. */
  current_logo_url?: string
  seasons: OwnerSeason[]
}

export type LeagueOwnerHistory = {
  league_id: number
  years: number[]
  owners: OwnerHistory[]
}

export async function fetchOwnerHistory(
  leagueId: number,
  refresh = false,
): Promise<LeagueOwnerHistory> {
  const url = `/api/leagues/${leagueId}/owner_history${refresh ? '?refresh=true' : ''}`
  return jsonFetch<LeagueOwnerHistory>(url)
}

export type RoundLabel =
  | 'regular'
  | 'playoff'
  | 'semifinal'
  | 'championship'
  | 'consolation'

export type ScoreboardMatchup = {
  week: number
  is_playoff: boolean
  round_label: RoundLabel
  is_bye: boolean
  team_a_id: number
  team_a_name: string
  team_a_owner: string
  team_a_score: number
  team_b_id: number
  team_b_name: string
  team_b_owner: string
  team_b_score: number
  winner_id: number | null
}

export type SeasonScoreboard = {
  league_id: number
  year: number
  weeks: number[]
  matchups: ScoreboardMatchup[]
}

export async function fetchScoreboard(
  leagueId: number,
  year: number,
  refresh = false,
): Promise<SeasonScoreboard> {
  const url = `/api/leagues/${leagueId}/seasons/${year}/scoreboard${refresh ? '?refresh=true' : ''}`
  return jsonFetch<SeasonScoreboard>(url)
}

export type BoxPlayer = {
  name: string
  player_id: number
  position: string
  slot_position: string
  pro_team: string
  points: number
  projected_points: number
}

export type BoxScoreTeam = {
  team_id: number
  team_name: string
  owner_name: string
  total_points: number
  projected_points: number
  lineup: BoxPlayer[]
}

export type BoxScoreMatchup = {
  week: number
  is_playoff: boolean
  matchup_type: string
  home: BoxScoreTeam | null
  away: BoxScoreTeam | null
}

export type WeekBoxScores = {
  league_id: number
  year: number
  week: number
  matchups: BoxScoreMatchup[]
}

export async function fetchBoxScores(
  leagueId: number,
  year: number,
  week: number,
  refresh = false,
): Promise<WeekBoxScores> {
  const url = `/api/leagues/${leagueId}/seasons/${year}/weeks/${week}/box_scores${refresh ? '?refresh=true' : ''}`
  return jsonFetch<WeekBoxScores>(url)
}

/** One player on a roster in a week: slot is where he was that week (BE, IR or a starting slot). */
export type RosterPlayer = {
  player_id: number
  name: string
  position: string
  slot_position: string
  pro_team: string
}

export type RosterSnapshot = { week: number; players: RosterPlayer[] }

/** A team's roster at the start of a season (its first game) and at the end
 * (its last game, or its latest so far while `in_progress`). 2019 on. */
export type SeasonRosters = {
  league_id: number
  year: number
  team_id: number
  supported: boolean
  in_progress: boolean
  start: RosterSnapshot | null
  end: RosterSnapshot | null
}

export async function fetchSeasonRosters(leagueId: number, year: number, teamId: number): Promise<SeasonRosters> {
  return jsonFetch<SeasonRosters>(`/api/leagues/${leagueId}/seasons/${year}/teams/${teamId}/rosters`)
}

export type HeadToHeadMatchup = {
  year: number
  week: number
  is_playoff: boolean
  round_label: RoundLabel
  owner_a_team_id: number
  owner_b_team_id: number
  owner_a_team_name: string
  owner_b_team_name: string
  owner_a_score: number
  owner_b_score: number
  winner_owner_id: string | null
}

export type HeadToHeadStats = {
  owner_a_id: string
  owner_b_id: string
  owner_a_name: string
  owner_b_name: string
  owner_a_team_name: string
  owner_b_team_name: string
  total_matchups: number
  owner_a_wins: number
  owner_b_wins: number
  ties: number
  owner_a_total_pf: number
  owner_b_total_pf: number
  owner_a_avg_pf: number
  owner_b_avg_pf: number
  playoff_matchups: number
  owner_a_playoff_wins: number
  owner_b_playoff_wins: number
  playoff_ties: number
  matchups: HeadToHeadMatchup[]
}

export type RivalryLastMeeting = {
  year: number
  week: number
  /** From the owner's side. */
  result: 'W' | 'L' | 'T'
  score: number
  opponent_score: number
  is_playoff: boolean
  own_team_id: number
  opponent_team_id: number
}

export type Rivalry = {
  opponent_id: string
  opponent_name: string
  opponent_team_name: string
  meetings: number
  wins: number
  losses: number
  ties: number
  points_for: number
  points_against: number
  avg_pf: number | null
  avg_pa: number | null
  playoff_meetings: number
  playoff_wins: number
  playoff_losses: number
  last_meeting: RivalryLastMeeting | null
}

export type RivalrySummary = {
  owner_id: string
  owner_name: string
  owner_team_name: string
  /** Every other owner, most meetings first. */
  opponents: Rivalry[]
}

/** One owner's record against every other owner, in one request. */
export async function fetchHeadToHeadSummary(leagueId: number, owner: string): Promise<RivalrySummary> {
  return jsonFetch<RivalrySummary>(`/api/leagues/${leagueId}/head_to_head/summary?${new URLSearchParams({ owner })}`)
}

export async function fetchHeadToHead(
  leagueId: number,
  ownerA: string,
  ownerB: string,
): Promise<HeadToHeadStats> {
  const params = new URLSearchParams({ owner_a: ownerA, owner_b: ownerB })
  return jsonFetch<HeadToHeadStats>(`/api/leagues/${leagueId}/head_to_head?${params}`)
}

export type TeamHubPlayer = {
  name: string
  player_id: number
  position: string
  lineup_slot: string
  pro_team: string
  total_points: number
  injury_status: string
}

export type TeamHubLastMatchup = {
  year: number
  week: number
  round_label: RoundLabel
  is_playoff: boolean
  own_team_id: number
  own_team_name: string
  own_score: number
  opp_team_id: number
  opp_team_name: string
  opp_owner_name: string
  opp_score: number
  result: 'W' | 'L' | 'T' | 'U'
}

export type TeamHubAccolades = {
  championships: number
  runner_ups: number
  third_places: number
  last_places: number
  championship_years: number[]
  runner_up_years: number[]
  third_place_years: number[]
  last_place_years: number[]
}

export type RecordEntry = {
  value: number
  year: number
  week: number
  opponent: string
  own_team_id: number
  opp_team_id: number
}

export type TeamHubRecords = {
  highest_score: RecordEntry | null
  lowest_score: RecordEntry | null
  biggest_win_margin: RecordEntry | null
  biggest_loss_margin: RecordEntry | null
  longest_win_streak: number
  longest_loss_streak: number
}

export type TeamHubGame = {
  week: number
  round_label: RoundLabel
  is_playoff: boolean
  is_bye: boolean
  own_team_id: number
  own_team_name: string
  own_score: number
  opp_team_id: number | null
  opp_team_name: string
  opp_owner_name: string
  opp_score: number
  result: string // 'W', 'L', 'T', 'U', 'BYE'
}

export type TeamHub = {
  owner_id: string
  owner_name: string
  current_team_name: string
  selected_year: number
  selected_team_id: number
  selected_team_name: string
  /** The team's logo that season, "" for none. */
  selected_logo_url?: string
  selected_finish: number
  selected_avg_pf: number
  seasons_played: number
  avg_finish: number
  career_avg_pf: number
  ppr_avg_pf: number | null
  half_ppr_avg_pf: number | null
  standard_avg_pf: number | null
  available_years: number[]
  roster: TeamHubPlayer[]
  last_matchup: TeamHubLastMatchup | null
  schedule: TeamHubGame[]
  accolades: TeamHubAccolades
  records: TeamHubRecords
}

export async function fetchTeamHub(
  leagueId: number,
  ownerId: string,
  year?: number,
): Promise<TeamHub> {
  const q = year != null ? `?year=${year}` : ''
  return jsonFetch<TeamHub>(
    `/api/leagues/${leagueId}/owners/${encodeURIComponent(ownerId)}/hub${q}`,
  )
}

export type PositionTeamStats = {
  team_id: number
  team_name: string
  owner_id: string
  owner_name: string
  total_points: number
  games_played: number
  avg_ppg: number
  playoff_points: number
  playoff_games: number
  playoff_ppg: number
  made_playoffs: boolean
}

export type SeasonPositionStats = {
  position: string
  teams: PositionTeamStats[]
}

export type SeasonPositionalStats = {
  league_id: number
  year: number
  reg_season_count: number
  positions: SeasonPositionStats[]
  /** Weeks ESPN wouldn't serve, left out of the totals until a later retry.
   * Older servers omit it. */
  missing_weeks?: number[]
}

export type PositionOwnerAggregate = {
  owner_id: string
  owner_name: string
  current_team_name: string
  seasons_with_data: number
  total_points: number
  games_played: number
  avg_ppg: number
  playoff_points: number
  playoff_games: number
  playoff_ppg: number
}

export type PositionAggregate = {
  position: string
  owners: PositionOwnerAggregate[]
}

export type LeaguePositionalAggregate = {
  league_id: number
  years: number[]
  positions: PositionAggregate[]
  /** Season → weeks ESPN wouldn't serve (JSON keys are strings). */
  missing_weeks?: Record<string, number[]>
}

export async function fetchPositionalStatsForYear(
  leagueId: number,
  year: number,
  refresh = false,
): Promise<SeasonPositionalStats> {
  const url = `/api/leagues/${leagueId}/seasons/${year}/positional_stats${refresh ? '?refresh=true' : ''}`
  return jsonFetch<SeasonPositionalStats>(url)
}

export async function fetchPositionalStatsAggregate(
  leagueId: number,
  refresh = false,
): Promise<LeaguePositionalAggregate> {
  const url = `/api/leagues/${leagueId}/positional_stats/aggregate${refresh ? '?refresh=true' : ''}`
  return jsonFetch<LeaguePositionalAggregate>(url)
}

/** A player in a lineup call: started but shouldn't have been, or benched
 * but belonged in the best lineup. */
export type LineupPlayer = {
  player_id?: number | null
  name: string
  position: string
  /** The slot he was in that week (BE for the bench). */
  slot: string
  points: number
  /** For a bench player who belonged in the best lineup: the slot he'd have filled. */
  optimal_slot?: string | null
}

export type LineupWeekKind = 'regular' | 'playoff' | 'consolation'

/** One team's week: points scored against max PF, the most its roster
 * (bench included, IR not) could have scored. */
export type LineupWeek = {
  week: number
  kind: LineupWeekKind
  team_id: number
  actual_points: number
  optimal_points: number
  missed_points: number
  /** actual / optimal, 0–1. */
  efficiency: number
  bench_points: number
  should_have_started: LineupPlayer[]
  should_have_sat: LineupPlayer[]
  opponent_team_id?: number | null
  opponent_points?: number | null
  result?: 'W' | 'L' | 'T' | null
  /** Lost or tied, but the best lineup would have won. */
  optimal_would_win: boolean
}

export type LineupSummary = {
  games: number
  actual_points: number
  optimal_points: number
  missed_points: number
  missed_per_game: number
  efficiency: number
  /** Weeks the best lineup was the one set. */
  perfect_weeks: number
  /** Games lost or tied that the best lineup would have won. */
  losses_to_lineup: number
}

export type LineupTeam = {
  team_id: number
  team_name: string
  logo_url?: string
  owner_id: string
  owner_name: string
  regular_season: LineupSummary
  playoffs: LineupSummary
  weeks: LineupWeek[]
}

export type SeasonLineups = {
  league_id: number
  year: number
  reg_season_count: number
  /** The league's starting slots and how many of each. */
  slot_counts: Record<string, number>
  teams: LineupTeam[]
  missing_weeks?: number[]
}

export type LineupOwnerAggregate = {
  owner_id: string
  owner_name: string
  current_team_name: string
  current_logo_url?: string
  seasons_with_data: number
  regular_season: LineupSummary
  playoffs: LineupSummary
}

export type LineupBlunder = LineupWeek & {
  year: number
  owner_id: string
  owner_name: string
  team_name: string
}

export type LeagueLineupsAggregate = {
  league_id: number
  years: number[]
  owners: LineupOwnerAggregate[]
  /** The most points left on the bench in a week, most first. */
  worst_weeks: LineupBlunder[]
  /** Season → weeks ESPN wouldn't serve (JSON keys are strings). */
  missing_weeks?: Record<string, number[]>
}

export async function fetchLineupsForYear(
  leagueId: number,
  year: number,
  refresh = false,
): Promise<SeasonLineups> {
  return jsonFetch<SeasonLineups>(
    `/api/leagues/${leagueId}/seasons/${year}/lineups${refresh ? '?refresh=true' : ''}`,
  )
}

export async function fetchLineupsAggregate(
  leagueId: number,
  refresh = false,
): Promise<LeagueLineupsAggregate> {
  return jsonFetch<LeagueLineupsAggregate>(
    `/api/leagues/${leagueId}/lineups/aggregate${refresh ? '?refresh=true' : ''}`,
  )
}

// --------------------------------------------------------------------- //
// Power rankings
// --------------------------------------------------------------------- //

export type PowerRankingPostSummary = {
  id: number
  season: number
  /** The week the post looks ahead to: preseason rankings are week 1. */
  week: number
  posted_at: string
  title: string
  author: string
  /** Written by someone other than the league's regular writer. */
  is_guest: boolean
  kind: 'rankings' | 'preview'
  format: 'text' | 'image'
  has_image: boolean
  has_entries: boolean
  note: string | null
}

export type PowerRankingPost = PowerRankingPostSummary & { text: string }

export type PowerRankingEntry = {
  team_id: number
  rank: number
  /** Places moved since the previous week, positive is up; null in week 1. */
  change: number | null
  /** Movement as the author wrote it, posted weeks only. */
  posted_change: string | null
  record: string
  /** Place in the standings entering the week; null in week 1. */
  standing: number | null
  points_for: number
  written_name: string
  blurb: string
}

/** Where a week's ranks came from. Anything but `posted` is assumed: no
 * rankings were posted that week, so the nearest week's are shown. */
export type PowerRankingSource = 'posted' | 'carried_forward' | 'carried_back'

export type PowerRankingWeek = {
  week: number
  source: PowerRankingSource
  source_week: number
  post_id: number | null
  /** Other posts that week: a tier list, a second set of rankings. */
  extra_post_ids: number[]
  entries: PowerRankingEntry[]
  /** [team_a_id, team_b_id, winner_id] for each regular-season game played. */
  games: [number, number, number | null][]
}

export type PowerRankingTeam = {
  team_id: number
  team_name: string
  owner_id: string
  owner_name: string
  /** Place after the playoffs; null while the season is in progress. */
  final_standing: number | null
  /** Regular-season standing (current, for a season in progress). */
  reg_standing: number | null
}

export type PowerRankingSeason = {
  season: number
  reg_weeks: number
  last_week: number
  live: boolean
  teams: PowerRankingTeam[]
  weeks: PowerRankingWeek[]
  previews: number[]
}

export type PowerRankings = {
  league_id: number
  primary_author: string | null
  posts: PowerRankingPostSummary[]
  seasons: PowerRankingSeason[]
}

export async function fetchPowerRankings(leagueId: number): Promise<PowerRankings> {
  return jsonFetch<PowerRankings>(`/api/leagues/${leagueId}/power_rankings`)
}

export async function fetchPowerRankingPost(
  leagueId: number,
  postId: number,
): Promise<PowerRankingPost> {
  return jsonFetch<PowerRankingPost>(`/api/leagues/${leagueId}/power_rankings/posts/${postId}`)
}

/** Image URLs go straight into <img src>, which fetch()'s base-path prefix
 * never sees, so the prefix is added here. */
export function powerRankingImageUrl(leagueId: number, postId: number): string {
  return `${BASE_PATH}/api/leagues/${leagueId}/power_rankings/posts/${postId}/image`
}

export async function importPowerRankings(
  leagueId: number,
  file: unknown,
): Promise<{ posts: number; rankings: number; seasons: number[] }> {
  return jsonFetch(`/api/leagues/${leagueId}/power_rankings/import`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(file),
  })
}

export async function deletePowerRankings(leagueId: number): Promise<void> {
  await jsonFetch(`/api/leagues/${leagueId}/power_rankings`, { method: 'DELETE' })
}
